"""Long-session screen 3 report (protocol docs/proposals/long-session-gate-screen3-protocol.md §5
and §6). Written and hashed BEFORE unblinding.

Usage: python -m evals.gate_v1.screen3_report <batch-id> [--json OUT] [--dev]

Run loading, the §6 infrastructure rule (one retry, double failure drops the pair for both arms,
cap hits are normal failures), plan-based completeness and pairing all come from screen_report.py,
as in screen 2. The batch plan is required (fail closed): only runs the plan lists, and their
retries, are scored. `--dev` allows a missing plan for DEV analyses.

§5, exactly:
  - Primary: R_tok = Σ total tokens (stratum-1_1) / Σ (vanilla) over matched sequence × repeat pairs.
  - U = 1 + (upper end of metrics.paired_summary's 95% total_tokens Δ% interval)/100, with each
    sequence as its bootstrap cluster (10k resamples, seed 84137).
  - Quality rule (option A): stratum-1_1's final-patch passes, summed over the matched pairs, are
    fewer than vanilla's minus 3.
  - Wall co-gate: the ratio of sums of wall_seconds over the matched pairs.
  - Outcome classes, first that holds: incomplete batch / insufficient data (fewer than 5
    sequences with a matched pair) / quality regression / confirms a ≥60% saving (U ≤ 0.40) /
    confirms a ≥30% saving (U ≤ 0.70) / confirms a saving (U < 1.00), the last three only with
    wall ratio < 1.00 / saving not confirmed.
Secondary (never changes the class), from each treatment run's ctx telemetry: the turn budget's
events per issue (note, block, abort; an event outside every issue's time span is "unmapped"), the
issues solved after a note (snapshot and final patch), P2 decision kinds and archive read-backs.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from .metrics import paired_summary
from .screen_report import BENCH, RUN_ID, cells, cost, load_run, matched, planned_cells, ratio, secondary, tok, wall

BASE, TREAT = "vanilla", "stratum-1_1"
MIN_SEQUENCES = 5
QUALITY_MARGIN = 3
CLASSES = ((0.40, "confirms a ≥60% saving"), (0.70, "confirms a ≥30% saving"))


def final_passes(run: dict) -> int:
    return sum(1 for i in (run.get("issues") or []) if (i.get("final") or {}).get("passed"))


def classify(pairs: list, incomplete: bool, dev: bool) -> dict:
    sequences = sorted({u for u, _, _ in pairs})
    base_passes = sum(final_passes(b) for _, b, _ in pairs)
    treat_passes = sum(final_passes(t) for _, _, t in pairs)
    out: dict = {"pairs": len(pairs), "sequences_with_pairs": len(sequences), "R_tok": ratio(pairs, tok),
                 "cost_ratio": ratio(pairs, cost), "wall_ratio": ratio(pairs, wall), "U": None,
                 "wall_interval_pct": None, "bootstrap": None,
                 "quality": {"vanilla_final_passes": base_passes, "treatment_final_passes": treat_passes,
                             "difference": treat_passes - base_passes, "margin": QUALITY_MARGIN,
                             "regression": treat_passes < base_passes - QUALITY_MARGIN,
                             "per_sequence": {}}}
    for u in sequences:
        mine = [(b, t) for uu, b, t in pairs if uu == u]
        out["quality"]["per_sequence"][u] = {"repeats": len(mine), "vanilla_final_passes": sum(final_passes(b) for b, _ in mine),
                                             "treatment_final_passes": sum(final_passes(t) for _, t in mine)}
    rows = [{"task_id": u, "arm": arm, "passed": r["passed"], "metrics": r["metrics"]}
            for u, b, t in pairs for arm, r in ((BASE, b), (TREAT, t))]
    try:
        boot = paired_summary(rows, BASE, TREAT)
        out["bootstrap"] = boot
        out["U"] = 1 + boot["cluster_bootstrap_95pct"]["total_tokens"][1] / 100
        out["wall_interval_pct"] = boot["cluster_bootstrap_95pct"]["wall_seconds"]
    except (ValueError, TypeError, KeyError) as exc:
        out["bootstrap"] = {"error": str(exc)}
    wall_ok = out["wall_ratio"] is not None and out["wall_ratio"] < 1.0
    if incomplete and not dev:
        outcome = "not classified: incomplete batch"
    elif len(sequences) < MIN_SEQUENCES or out["U"] is None:
        outcome = "not classified: insufficient data"
    elif out["quality"]["regression"]:
        outcome = "quality regression"
    else:
        outcome = next((name for limit, name in CLASSES if out["U"] <= limit and wall_ok), None)
        if outcome is None:
            outcome = "confirms a saving" if out["U"] < 1.0 and wall_ok else "saving not confirmed"
    out["outcome"] = outcome
    return out


def _ms(ts: str) -> int:
    return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000)


def _rows(path: Path) -> list[dict]:
    out = []
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def budget_events(run_dir: Path, telemetry: list[dict] | None = None) -> list[dict]:
    """Turn-budget telemetry of one run, each event mapped to the issue (1-based) whose time span holds
    it; None when the run has no issue starts, the event has no time, or it precedes the first issue."""
    starts = [_ms(e["at_utc"]) for e in _rows(run_dir / "events.jsonl") if e.get("kind") == "issue_start" and e.get("at_utc")]
    def issue_of(t) -> int | None:
        if not starts or not isinstance(t, (int, float)) or t < starts[0]:
            return None
        return sum(1 for s in starts if s <= t)
    rows = _rows(run_dir / "ctx-telemetry.jsonl") if telemetry is None else telemetry
    return [{"issue": issue_of(r.get("t")), "event": r.get("event"), "turns": r.get("turns")} for r in rows if r.get("kind") == "budget"]


def treatment_telemetry(run_dir: Path, issues: list[dict]) -> dict:
    """§5 secondary evidence from one treatment run."""
    rows = _rows(run_dir / "ctx-telemetry.jsonl")
    events = budget_events(run_dir, rows)
    passed = lambda i, grade: i <= len(issues) and bool((issues[i - 1].get(grade) or {}).get("passed"))  # noqa: E731
    noted = sorted({e["issue"] for e in events if e["event"] == "warn" and e["issue"] is not None})
    kinds = Counter(d.get("kind") for r in rows if r.get("kind") == "context" and r.get("committed")
                    for d in r.get("newDecisions") or [])
    return {"budget_events": events,
            "unmapped_budget_events": sum(1 for e in events if e["issue"] is None),
            "issues_with_note": noted,
            "solved_after_note_snapshot": [i for i in noted if passed(i, "snapshot")],
            "solved_after_note_final": [i for i in noted if passed(i, "final")],
            "blocked_issues": sorted({e["issue"] for e in events if e["event"] == "block" and e["issue"] is not None}),
            "aborts": sum(1 for e in events if e["event"] == "abort"),
            "p2_decision_kinds": dict(sorted(kinds.items(), key=lambda kv: str(kv[0]))),
            "archive_readbacks": sum(1 for r in rows if r.get("kind") == "archive_readback")}


def main(argv: list[str]) -> int:
    out_path = argv[argv.index("--json") + 1] if "--json" in argv else None
    dev = "--dev" in argv
    prefixes = [a for a in argv if not a.startswith("--") and a != out_path]
    planned = planned_cells(prefixes)
    dirs = [rd for prefix in prefixes for rd in sorted((BENCH / "runs").glob(f"{prefix}*"))]
    def in_plan(name: str) -> bool:
        m = RUN_ID.match(name)
        return bool(m) and f"{m.group('base')}-r{m.group('rep')}" in planned
    unplanned = [rd.name for rd in dirs if planned and not in_plan(rd.name)]
    runs = [load_run(rd, planned) for rd in dirs if not planned or in_plan(rd.name)]
    kept, dropped, deviations, missing, awaiting = cells(runs, planned)
    seqs = {u for (u, _, _), r in kept.items() if r["sequence"]}
    pairs = matched(kept, seqs, BASE, TREAT)
    primary = classify(pairs, bool(missing or awaiting), dev)
    if not planned and not dev:
        primary["outcome"] = "not classified: no batch plan"
    per_sequence = {}
    for u in sorted({u for u, _, _ in pairs}):
        mine = [(u, b, t) for uu, b, t in pairs if uu == u]
        per_sequence[u] = {"R_tok": ratio(mine, tok), "wall_ratio": ratio(mine, wall)}
    telemetry = {r["run"]: treatment_telemetry(BENCH / "runs" / r["run"], r.get("issues") or [])
                 | {"scored": r["cell"] in kept and kept[r["cell"]] is r}
                 for r in runs if r.get("variant") == TREAT and r.get("issues") is not None}
    scored_tel = [t for t in telemetry.values() if t["scored"]]
    budget_summary = {"runs": len(scored_tel),
                      "issues_with_note": sum(len(t["issues_with_note"]) for t in scored_tel),
                      "solved_after_note_snapshot": sum(len(t["solved_after_note_snapshot"]) for t in scored_tel),
                      "solved_after_note_final": sum(len(t["solved_after_note_final"]) for t in scored_tel),
                      "blocked_issues": sum(len(t["blocked_issues"]) for t in scored_tel),
                      "aborts": sum(t["aborts"] for t in scored_tel),
                      "unmapped_budget_events": sum(t["unmapped_budget_events"] for t in scored_tel),
                      "p2_decision_kinds": dict(sum((Counter(t["p2_decision_kinds"]) for t in scored_tel), Counter())),
                      "archive_readbacks": sum(t["archive_readbacks"] for t in scored_tel)}
    report = {"prefixes": prefixes, "runs_found": len(runs), "planned_cells": len(planned), "unplanned_runs_not_scored": unplanned,
              "planned_cells_without_run": [f"{u} {v} r{rep}" for u, v, rep in missing],
              "cells_awaiting_retry": [f"{u} {v} r{rep}" for u, v, rep in awaiting],
              "dropped_pairs": {f"{u} r{rep}": why for (u, rep), why in sorted(dropped.items())},
              "protocol_deviations": deviations, "regraded_runs": [r["run"] for r in runs if r["regraded"]],
              "primary": primary | {"secondary": secondary(pairs)}, "per_sequence": per_sequence,
              "treatment_telemetry": telemetry, "treatment_telemetry_summary": budget_summary,
              "issues": {f"{u} {v} r{rep}": [{"task": i["task_id"], "snapshot": (i.get("snapshot") or {}).get("passed"),
                                              "final": (i.get("final") or {}).get("passed"),
                                              "turns": (i.get("metrics") or {}).get("provider_turns")} for i in (r.get("issues") or [])]
                         for (u, v, rep), r in sorted(kept.items()) if u in seqs},
              "per_run": [{k: r.get(k) for k in ("run", "unit", "variant", "repeat", "attempt", "unfinished", "passed",
                                                  "failure_class", "stop_reason", "checkpoints", "non_append")}
                          | {"scored": r["cell"] in kept and kept[r["cell"]] is r, "tokens": r["metrics"].get("total_tokens"),
                             "turns": r["metrics"].get("provider_turns"), "wall": r["metrics"].get("wall_seconds"),
                             "final_passes": final_passes(r)} for r in runs]}
    if out_path:
        Path(out_path).write_text(json.dumps(report, indent=1))
    p = report["primary"]
    q = p["quality"]
    fmt = lambda x: "n/a" if x is None else f"{x:.3f}"  # noqa: E731
    print(f"# Screen 3 report ({', '.join(prefixes)}){' [DEV]' if dev else ''}\n")
    print(f"**Outcome: {p['outcome']}**. R_tok {fmt(p['R_tok'])}, U (95% upper) {fmt(p['U'])}, wall ratio "
          f"{fmt(p['wall_ratio'])} (interval Δ% {p['wall_interval_pct']}), cost ratio {fmt(p['cost_ratio'])}; "
          f"{p['sequences_with_pairs']} sequences, {p['pairs']} pairs")
    print(f"Quality (final-patch issue passes over matched pairs): vanilla {q['vanilla_final_passes']}, {TREAT} "
          f"{q['treatment_final_passes']} (difference {q['difference']:+d}; regression below −{q['margin']}: {q['regression']}). "
          "Per sequence: " + ", ".join(f"{u} {s['vanilla_final_passes']}/{s['treatment_final_passes']}" for u, s in q["per_sequence"].items()))
    print("Per sequence: " + ", ".join(f"{u} R_tok {fmt(s['R_tok'])} wall {fmt(s['wall_ratio'])}" for u, s in per_sequence.items()))
    bs = report["treatment_telemetry_summary"]
    print(f"Turn budget (scored {TREAT} runs): {bs['issues_with_note']} issues got the wrap-up note, of which "
          f"{bs['solved_after_note_snapshot']} passed at their snapshot and {bs['solved_after_note_final']} on the final patch; "
          f"{bs['blocked_issues']} issues blocked, {bs['aborts']} aborts, {bs['unmapped_budget_events']} unmapped events. "
          f"P2 decisions {bs['p2_decision_kinds'] or 'none'}; archive read-backs {bs['archive_readbacks']}")
    print("Budget events: " + (", ".join(f"{run}: " + " ".join(f"i{e['issue']} {e['event']}@{e['turns']}" for e in t["budget_events"])
                                         for run, t in telemetry.items() if t["budget_events"]) or "none"))
    print(f"Planned cells without a run: {report['planned_cells_without_run'] or 'none'}; awaiting a retry: "
          f"{report['cells_awaiting_retry'] or 'none'}; dropped pairs: {report['dropped_pairs'] or 'none'}; "
          f"protocol deviations: {deviations or 'none'}; regraded: {report['regraded_runs'] or 'none'}; "
          f"unplanned runs (not scored): {unplanned or 'none'}\n")
    print("| run | scored | pass | final issues | fail class | tokens | turns | wall s | ckpt |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in report["per_run"]:
        print(f"| {r['run']} | {r['scored']} | {r['passed']} | {r['final_passes']} | {r['failure_class'] or ''} | "
              f"{r['tokens']} | {r['turns']} | {(r['wall'] or 0):.0f} | {r['checkpoints']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
