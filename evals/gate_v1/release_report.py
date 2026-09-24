"""Stratum 1.0 release check (DEV): the release candidate against concurrent vanilla runs.

Usage: python -m evals.gate_v1.release_report --batch BATCH [--rc VARIANT] [--json PATH]

Applies the rules written before any 1.0 run (ds/.bench/analysis/release-1.0-check.md):
- stop-ship on quality if the RC's final passes are <= vanilla's - 4 (lost issues listed from -2);
- stop-ship on stability if an RC run logged an extension error record;
- every default lever must show in the telemetry where it applies.
It also checks, for requirement hits, whether the agent opened a hinted document while working
on the issue the hint was given for. Tokens, cost and time are descriptive only. Historical
screen-2 runs of the same sequences are shown as a drift check. DEV evidence, not a screen.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from . import screen_report as S

HISTORICAL = "screen2-seq"
FIELDS = {
    "tokens": lambda r: r["metrics"].get("total_tokens"),
    "cost_usd": lambda r: r["metrics"].get("recomputed_cost_usd"),
    "uncached_input_plus_output": lambda r: r["metrics"].get("uncached_input_plus_output"),
    "turns": lambda r: r["metrics"].get("provider_turns"),
    "wall_seconds": lambda r: r["metrics"].get("wall_seconds"),
}
SPEC_LINE = re.compile(r"\[stratum: requirement docs that mention this task[^\]]*\]")
SPEC_DOC = re.compile(r"(?:^|: | · )([^\s()·]+\.[A-Za-z0-9]{1,6}) \(")


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def issue_string(run: dict) -> str:
    return "".join("P" if (i.get("final") or {}).get("passed") else "F" for i in run.get("issues") or [])


def final_passes(run: dict) -> int:
    return issue_string(run).count("P")


def load_batch(bench: Path, batch: str) -> tuple[dict, dict, list, list]:
    planned = S.planned_cells([batch])
    runs = []
    for rd in sorted((bench / "runs").glob(f"{batch}-*")):
        if rd.is_dir():
            row = S.load_run(rd, planned)
            row["directory"] = rd
            runs.append(row)
    kept, dropped, deviations, missing, awaiting = S.cells(runs, planned)
    return kept, dropped, deviations, missing + awaiting


def issue_windows(transcript: list[dict]) -> list[tuple[int, int]]:
    """Transcript index ranges of each user task (issue), in order."""
    starts = [i for i, row in enumerate(transcript) if (row.get("message") or {}).get("role") == "user"]
    return [(s, starts[k + 1] if k + 1 < len(starts) else len(transcript)) for k, s in enumerate(starts)]


def spec_hits_followed(rd: Path) -> list[dict]:
    """For each hint, the documents it named and whether the agent opened one in that issue."""
    transcript = read_jsonl(rd / "transcript.jsonl")
    out = []
    windows = issue_windows(transcript)
    for issue_no, (start, end) in enumerate(windows, 1):
        # The hidden message is added right before or after the task's user message.
        lo = windows[issue_no - 2][1] if issue_no > 1 else 0
        hint_rows = [row for row in transcript[max(lo, start - 3):min(end, start + 3)]
                     if (row.get("message") or {}).get("customType") == "stratum-briefing"]
        text = " ".join(str((row.get("message") or {}).get("content", "")) for row in hint_rows)
        m = SPEC_LINE.search(text)
        if not m:
            continue
        docs = SPEC_DOC.findall(m.group(0))
        opened = set()
        for row in transcript[start:end]:
            msg = row.get("message") or {}
            if msg.get("role") != "assistant":
                continue
            for block in msg.get("content") or []:
                if block.get("type") != "toolCall":
                    continue
                args = json.dumps(block.get("arguments") or {})
                for doc in docs:
                    if doc in args:
                        opened.add(doc)
        out.append({"issue": issue_no, "docs": docs, "opened": sorted(opened)})
    return out


def lever_check(rd: Path) -> dict:
    tel = read_jsonl(rd / "ctx-telemetry.jsonl")
    transcript = read_jsonl(rd / "transcript.jsonl")
    kinds = {}
    for row in tel:
        kinds[row.get("kind")] = kinds.get(row.get("kind"), 0) + 1
    start = next((row for row in tel if row.get("kind") == "start"), None)
    card = any("[stratum repo card" in str((row.get("message") or {}).get("content", "")) for row in transcript
               if (row.get("message") or {}).get("customType") == "stratum-briefing")
    return {
        "start": {k: start.get(k) for k in ("version", "slim", "parallel", "card", "testHint", "specHits", "briefing", "tailGuard", "warnings")} if start else None,
        "card_injected": card,
        "spechits_records": kinds.get("spechits", 0),
        "spechits_nonempty": sum(1 for row in tel if row.get("kind") == "spechits" and row.get("chars", 0) > 0),
        "testhints": kinds.get("testhint", 0),
        "projections": kinds.get("project", 0),
        "checkpoints": sum(1 for row in tel if row.get("kind") == "context" and row.get("committed") is True),
        "archive_readbacks": kinds.get("archive_readback", 0),
        "errors": [row for row in tel if row.get("kind") == "error"],
        "tailguard_notes": kinds.get("tailguard", 0),
    }


def aggregate(rows: list[dict]) -> dict:
    out = {"runs": len(rows), "final_passes": sum(final_passes(r) for r in rows)}
    for name, get in FIELDS.items():
        values = [get(r) for r in rows]
        out[name] = sum(values) if rows and all(v is not None for v in values) else None
    return out


def build(bench: Path, batch: str, rc: str) -> dict:
    kept, dropped, deviations, pending = load_batch(bench, batch)
    hist_kept, _, _, _ = load_batch(bench, HISTORICAL)
    units = sorted({u for (u, _, _) in kept})
    per_unit = {}
    pairs = []
    for unit in units:
        rc_runs = [r for (u, v, _), r in sorted(kept.items()) if u == unit and v == rc]
        van_runs = [r for (u, v, _), r in sorted(kept.items()) if u == unit and v == "vanilla"]
        hist = {arm: [r for (u, v, _), r in sorted(hist_kept.items()) if u == unit and v == arm] for arm in ("vanilla", "stratum-v2")}
        for (u, v, rep), r in sorted(kept.items()):
            if u == unit and v == rc and (u, "vanilla", rep) in kept:
                pairs.append((unit, kept[(u, "vanilla", rep)], r))
        per_unit[unit] = {
            "rc": aggregate(rc_runs) | {"issues": [issue_string(r) for r in rc_runs], "runs_ids": [r["run"] for r in rc_runs],
                                         "stop_reasons": [r.get("stop_reason") for r in rc_runs]},
            "vanilla": aggregate(van_runs) | {"issues": [issue_string(r) for r in van_runs]},
            "historical": {arm: aggregate(rows) | {"issues": [issue_string(r) for r in rows]} for arm, rows in hist.items()},
            "levers": {r["run"]: lever_check(r["directory"]) for r in rc_runs},
            "spec_hits": {r["run"]: spec_hits_followed(r["directory"]) for r in rc_runs},
        }
    ratios = {}
    for name, get in FIELDS.items():
        b = [get(x) for _, x, _ in pairs]
        t = [get(y) for _, _, y in pairs]
        ratios[name] = sum(t) / sum(b) if pairs and all(v is not None for v in b + t) and sum(b) else None
    rc_total = sum(final_passes(y) for _, _, y in pairs)
    van_total = sum(final_passes(x) for _, x, _ in pairs)
    lost = []
    for unit, x, y in pairs:
        for k, (a, b) in enumerate(zip(issue_string(x), issue_string(y)), 1):
            if a == "P" and b == "F":
                lost.append(f"{unit} issue {k} ({y['run']})")
    errors = {run: lv["errors"] for u in per_unit.values() for run, lv in u["levers"].items() if lv["errors"]}
    return {
        "kind": "Stratum 1.0 release check (DEV; concurrent vanilla, historical screen-2 runs for drift)",
        "batch": batch, "rc": rc, "pairs": len(pairs), "pending": [f"{u} {v} r{rep}" for u, v, rep in pending],
        "dropped": {f"{u} r{rep}": why for (u, rep), why in dropped.items()}, "deviations": deviations,
        "per_unit": per_unit, "ratios_rc_over_vanilla": ratios,
        "quality": {"rc_final_passes": rc_total, "vanilla_final_passes": van_total, "difference": rc_total - van_total,
                    "stop_ship": rc_total - van_total <= -4, "attribution_needed": rc_total - van_total <= -2,
                    "issues_vanilla_passed_rc_failed": lost},
        "stability": {"stop_ship": bool(errors), "error_records": errors},
    }


def render(rep: dict) -> str:
    lines = [f"# Stratum 1.0 release check: {rep['batch']} [DEV]", "",
             f"RC arm `{rep['rc']}` against concurrent vanilla, {rep['pairs']} matched pairs. Pending: {rep['pending'] or 'none'}. "
             f"Dropped: {rep['dropped'] or 'none'}. Deviations: {rep['deviations'] or 'none'}.", "",
             "| sequence | RC issues | vanilla issues | historical vanilla | historical stratum-v2 | RC tokens | vanilla tokens | RC turns | vanilla turns |",
             "|---|---|---|---|---|---:|---:|---:|---:|"]
    for unit, u in rep["per_unit"].items():
        fmt = lambda v: "—" if v is None else f"{v:,.0f}"
        lines.append(f"| {unit} | {' '.join(u['rc']['issues'])} | {' '.join(u['vanilla']['issues'])} | "
                     f"{' '.join(u['historical']['vanilla']['issues'])} | {' '.join(u['historical']['stratum-v2']['issues'])} | "
                     f"{fmt(u['rc']['tokens'])} | {fmt(u['vanilla']['tokens'])} | {fmt(u['rc']['turns'])} | {fmt(u['vanilla']['turns'])} |")
    q = rep["quality"]
    lines += ["", f"Quality: RC {q['rc_final_passes']} vs vanilla {q['vanilla_final_passes']} final passes "
              f"(difference {q['difference']:+d}); stop-ship {q['stop_ship']}; attribution needed {q['attribution_needed']}; "
              f"issues vanilla passed and the RC failed: {q['issues_vanilla_passed_rc_failed'] or 'none'}.",
              f"Stability: stop-ship {rep['stability']['stop_ship']}; error records: {rep['stability']['error_records'] or 'none'}.",
              "Ratios RC/vanilla (ratio of sums, descriptive): " + ", ".join(
                  f"{k}={v:.3f}" if v is not None else f"{k}=n/a" for k, v in rep["ratios_rc_over_vanilla"].items()), "",
              "Levers per RC run:"]
    for unit, u in rep["per_unit"].items():
        for run, lv in u["levers"].items():
            lines.append(f"- {run}: start={lv['start']}; card={lv['card_injected']}; spechits={lv['spechits_nonempty']}/{lv['spechits_records']}; "
                         f"testhints={lv['testhints']}; projections={lv['projections']}; checkpoints={lv['checkpoints']}; "
                         f"readbacks={lv['archive_readbacks']}; errors={len(lv['errors'])}; spec-hint follow-up={u['spec_hits'].get(run)}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bench", type=Path, default=S.BENCH)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--rc", default="stratum-1.0")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    rep = build(args.bench, args.batch, args.rc)
    if args.json:
        args.json.write_text(json.dumps(rep, indent=2, default=str))
    print(render(rep), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
