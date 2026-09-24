"""Exploratory v3 pilot against historical Screen 2 controls.

Usage: python -m evals.gate_v1.pilot_report [--bench PATH] [--json PATH]
                                           [--pilot BATCH --treatment VARIANT]
Incomplete pilot cells are disclosed and never counted in ratios. This is DEV
analysis: historical controls and a combined treatment cannot identify a lever.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime
from pathlib import Path

from . import screen_report as S
from .screen2_report import final_passes

PILOT = "pilot-v3"
CONTROL = "screen2-seq"
UNITS = ("seq2-umwelt-01", "seq2-umwelt-02", "seq2-llm-01", "seq2-pi-01", "seq2-openra-01")
ARMS = ("vanilla", "stratum-v2", "stratum-v3")
FIELDS = {
    "tokens": lambda r: r["metrics"].get("total_tokens"),
    "cost_usd": lambda r: r["metrics"].get("recomputed_cost_usd"),
    "uncached_input_plus_output": lambda r: r["metrics"].get("uncached_input_plus_output"),
    "turns": lambda r: r["metrics"].get("provider_turns"),
    "wall_seconds": lambda r: r["metrics"].get("wall_seconds"),
    "provider_seconds": lambda r: (r["metrics"].get("timing") or {}).get("provider_latency_seconds"),
    "tool_seconds": lambda r: (r["metrics"].get("timing") or {}).get("tool_seconds"),
    "final_passes": final_passes,
}
RATIO_FIELDS = tuple(k for k in FIELDS if k != "final_passes")
REPLAY_SCRIPT = Path(__file__).resolve().parents[1] / "replay" / "decision_replay.ts"


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            pass  # The writer may be appending its current line.
    return rows


def timestamp_ms(row: dict) -> int | None:
    if isinstance(row.get("t"), (int, float)):
        return int(row["t"])
    if row.get("at_utc"):
        return int(datetime.fromisoformat(row["at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
    return None


def event_at(events: list[dict], t: int) -> tuple[str | None, int]:
    """Issue and provider turn at an extension event, using the runner's event clock."""
    issue, turn = None, 0
    for event in events:
        at = timestamp_ms(event)
        if at is None or at > t:
            break
        if event.get("kind") == "issue_start":
            issue, turn = event.get("issue_id"), 0
        elif event.get("kind") == "provider_response":
            turn += 1
    return issue, turn


def replay_decisions(rd: Path) -> dict:
    """Fixed-trace reconstruction; keeps the pilot checkout and transcripts read-only."""
    if not (rd / "transcript.jsonl").exists():
        return {"source": "reconstructed by replay", "error": "no transcript yet"}
    try:
        proc = subprocess.run(["bun", str(REPLAY_SCRIPT), str(rd)], capture_output=True, text=True,
                              timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"source": "reconstructed by replay", "error": str(exc)}
    if proc.returncode:
        return {"source": "reconstructed by replay", "error": proc.stderr[-1000:] or f"exit {proc.returncode}"}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"source": "reconstructed by replay", "error": "non-JSON replay output"}


def telemetry(rd: Path, run: dict) -> dict:
    telemetry_present = (rd / "ctx-telemetry.jsonl").exists()
    tel = read_jsonl(rd / "ctx-telemetry.jsonl")
    events = read_jsonl(rd / "events.jsonl")
    transcript = read_jsonl(rd / "transcript.jsonl")
    card_texts = [r.get("message", {}).get("content", "") for r in transcript
                  if r.get("message", {}).get("customType") == "stratum-briefing"]
    card_texts = [x for x in card_texts if isinstance(x, str)]
    issue_passes = {i.get("task_id"): bool((i.get("final") or {}).get("passed")) for i in run.get("issues") or []}
    fires = []
    for row in tel:
        if row.get("kind") != "tailguard":
            continue
        issue, turn = event_at(events, row.get("t", 0))
        fires.append({"issue": issue, "turn": turn, "names": row.get("names", []),
                      "solved_afterwards": issue_passes.get(issue) if issue else None})
    reads = []
    for row in transcript:
        msg = row.get("message") or {}
        if msg.get("role") != "assistant":
            continue
        for block in msg.get("content") or []:
            if block.get("type") != "toolCall":
                continue
            args = block.get("arguments") or {}
            command = str(args.get("command", ""))
            path = str(args.get("path", ""))
            if "ctx-archive/" in command or "ctx-archive/" in path:
                reads.append({"tool": block.get("name"), "path_or_command": path or command})
    contexts = [r for r in tel if r.get("kind") == "context"]
    replay = replay_decisions(rd)
    return {"card_has_written_requirements": any("written requirements:" in x for x in card_texts),
            "card_observed": bool(card_texts),
            "telemetry_present": telemetry_present,
            "boundary_earlier_task_stubs": (replay.get("kinds") or {}).get("earlier-task"),
            "decision_kinds_reconstructed_by_replay": replay,
            "context_decisions_max": max((r.get("decisions", 0) for r in contexts), default=0) if telemetry_present else None,
            "tailguard_fires": fires if telemetry_present else None,
            "checkpoints": sum(r.get("committed") is True for r in contexts) if telemetry_present else None,
            "archive_reads_back": reads}


def plan_for(bench: Path, batch: str, units=UNITS, arms=ARMS) -> dict[str, tuple[str, str, int]]:
    path = bench / "batches" / f"{batch}-plan.json"
    if not path.exists():
        return {}
    out = {}
    for row in json.loads(path.read_text()):
        arm_path = Path(row["arm"])
        if not arm_path.is_absolute():
            arm_path = (bench.parent / "stratum" / arm_path).resolve()
        arm = json.loads(arm_path.read_text())
        unit, variant, repeat = Path(row["task"]).name, arm.get("variant") or arm["name"], int(row["repeat"])
        if unit in units and variant in arms:
            out[f"{batch}-{unit}-{variant}-r{repeat}"] = (unit, variant, repeat)
    return out


def selected_runs(bench: Path, batch: str, planned: dict, pilot: str = PILOT) -> tuple[list[dict], list[str]]:
    runs, unplanned = [], []
    for rd in sorted((bench / "runs").glob(f"{batch}-*")):
        if not rd.is_dir():
            continue
        m = S.RUN_ID.match(rd.name)
        base = f"{m.group('base')}-r{m.group('rep')}" if m else ""
        if base not in planned:
            # Other historical sequences are expected and are not pilot data.
            if batch == pilot:
                unplanned.append(rd.name)
            continue
        row = S.load_run(rd, planned)
        row["directory"] = rd
        runs.append(row)
    return runs, unplanned


def aggregate(rows: list[dict]) -> dict:
    out = {"runs": len(rows)}
    for name, getter in FIELDS.items():
        values = [getter(r) for r in rows]
        out[name] = sum(values) if rows and all(v is not None for v in values) else None
    return out


def paired_ratio(kept: dict, units: list[str], baseline: str, treat: str = "stratum-v3") -> dict:
    pairs = [(u, rep, kept[(u, baseline, rep)], kept[(u, treat, rep)])
             for (u, arm, rep) in sorted(kept) if arm == treat and u in units
             and (u, baseline, rep) in kept]
    out = {"pairs": len(pairs), "repeats": [f"{u} r{rep}" for u, rep, _, _ in pairs]}
    for name in RATIO_FIELDS:
        get = FIELDS[name]
        bv, tv = [get(b) for _, _, b, _ in pairs], [get(t) for _, _, _, t in pairs]
        out[name] = sum(tv) / sum(bv) if pairs and all(v is not None for v in bv + tv) and sum(bv) else None
    return out


def pilot_units(bench: Path, batch: str) -> tuple[str, ...]:
    """Units (sequence ids) a pilot batch planned, in plan order."""
    path = bench / "batches" / f"{batch}-plan.json"
    if not path.exists():
        return UNITS
    return tuple(dict.fromkeys(Path(row["task"]).name for row in json.loads(path.read_text())))


def build_report(bench: Path, pilot: str = PILOT, treat: str = "stratum-v3") -> dict:
    units = UNITS if pilot == PILOT else pilot_units(bench, pilot)
    arms = ("vanilla", "stratum-v2", treat)
    plans = {pilot: plan_for(bench, pilot, units, arms), CONTROL: plan_for(bench, CONTROL, units, arms)}
    if not plans[pilot] or not plans[CONTROL]:
        raise ValueError("pilot and Screen 2 plans are required for DEV comparisons")
    loaded = {batch: selected_runs(bench, batch, plans[batch], pilot) for batch in plans}
    # S.cells drops a pair within a batch; a missing pilot must not discard an
    # independently completed historical control with the same unit/repeat.
    pilot_kept, pilot_dropped, pilot_dev, pilot_missing, pilot_await = S.cells(loaded[pilot][0], plans[pilot])
    control_kept, _, control_dev, control_missing, control_await = S.cells(loaded[CONTROL][0], plans[CONTROL])
    kept = pilot_kept | control_kept
    per_run = []
    for batch in (CONTROL, pilot):
        for row in loaded[batch][0]:
            record = {"run": row["run"], "unit": row["unit"], "arm": row["variant"], "repeat": row["repeat"],
                      "attempt": row["attempt"], "scored": kept.get(row["cell"]) is row,
                      "unfinished": row["unfinished"], **aggregate([row])}
            if batch == pilot:
                record["telemetry"] = telemetry(row["directory"], row)
            per_run.append(record)
    per_sequence = {}
    for unit in units:
        by_arm = {arm: aggregate([r for (u, v, _), r in kept.items() if u == unit and v == arm]) for arm in arms}
        expected = sum(u == unit for u, v, _ in plans[pilot].values() if v == treat)
        complete = by_arm[treat]["runs"] == expected and by_arm["stratum-v2"]["runs"] == expected
        # Stop decisions use all planned repeats. A partial sample is explicitly provisional.
        per_sequence[unit] = {"arms": by_arm,
                              "ratios": {arm: paired_ratio(kept, [unit], arm, treat) for arm in arms[:2]},
                              "stop_rule": {"complete": complete,
                                            "regression": (by_arm[treat]["final_passes"] < by_arm["stratum-v2"]["final_passes"])
                                            if complete else None}}
    return {"kind": "DEV exploratory pilot; historical controls, combined treatment",
            "pilot": pilot, "treatment": treat,
            "plans": {batch: len(plan) for batch, plan in plans.items()},
            "pending_pilot": [f"{u} {v} r{rep}" for u, v, rep in pilot_missing + pilot_await],
            "dropped_pilot": {f"{u} r{rep}": why for (u, rep), why in pilot_dropped.items()},
            "protocol_deviations": pilot_dev + control_dev,
            "unplanned_pilot_runs": loaded[pilot][1],
            "historical_missing": [f"{u} {v} r{rep}" for u, v, rep in control_missing + control_await],
            "per_run": per_run, "per_sequence": per_sequence,
            "overall_ratios": {arm: paired_ratio(kept, list(units), arm, treat) for arm in arms[:2]},
            "stop_rule": {"regressions": [u for u, r in per_sequence.items() if r["stop_rule"]["regression"] is True],
                          "pending": [u for u, r in per_sequence.items() if not r["stop_rule"]["complete"]]}}


def render(report: dict) -> str:
    treat = report.get("treatment", "stratum-v3")
    lines = [f"# DEV pilot {report.get('pilot', PILOT)} [historical controls]", "", f"Treatment {treat}; comparisons are descriptive and include only matched completed repeats.",
             f"Pilot pending: {len(report['pending_pilot'])}; stop-rule regressions: {report['stop_rule']['regressions']}; pending decisions: {report['stop_rule']['pending']}", ""]
    lines += ["| sequence | arm | runs | final passes | tokens | cost $ | uncached | turns | wall s | provider s | tool s |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for unit, entry in report["per_sequence"].items():
        for arm, a in entry["arms"].items():
            val = lambda key: "—" if a[key] is None else f"{a[key]:.3f}" if key == "cost_usd" else f"{a[key]:.0f}"
            lines.append(f"| {unit} | {arm} | {a['runs']} | {val('final_passes')} | {val('tokens')} | {val('cost_usd')} | {val('uncached_input_plus_output')} | {val('turns')} | {val('wall_seconds')} | {val('provider_seconds')} | {val('tool_seconds')} |")
        for arm, r in entry["ratios"].items():
            lines.append(f"- {unit} {treat}/{arm}, {r['pairs']} matched: " + ", ".join(f"{k}={r[k]:.3f}" if r[k] is not None else f"{k}=n/a" for k in RATIO_FIELDS))
    for arm, r in report["overall_ratios"].items():
        lines.append(f"Overall {treat}/{arm}, {r['pairs']} matched: " + ", ".join(f"{k}={r[k]:.3f}" if r[k] is not None else f"{k}=n/a" for k in RATIO_FIELDS))
    lines.append(f"\nLever telemetry ({treat}; decision kinds reconstructed by fixed-trace replay):")
    for row in report["per_run"]:
        if row["arm"] != treat:
            continue
        t = row["telemetry"]
        lines.append(f"- {row['run']}: card requirements={t['card_has_written_requirements'] if t['card_observed'] else 'unknown'}; "
                     f"decisions={t['decision_kinds_reconstructed_by_replay'].get('kinds', 'unavailable')}; "
                     f"checkpoints={t['checkpoints'] if t['checkpoints'] is not None else 'pending telemetry'}; archive reads={len(t['archive_reads_back'])}; "
                     f"guard={t['tailguard_fires']}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bench", type=Path, default=S.BENCH)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--pilot", default=PILOT, help="pilot batch id (default pilot-v3)")
    parser.add_argument("--treatment", default="stratum-v3", help="treatment arm variant in the pilot batch")
    args = parser.parse_args(argv)
    report = build_report(args.bench, args.pilot, args.treatment)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2))
    print(render(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
