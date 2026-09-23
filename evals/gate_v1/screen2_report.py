"""Long-session screen 2 report (protocol docs/proposals/long-session-gate-screen2-protocol.md §5
and §6). Written and hashed BEFORE unblinding.

Usage: python -m evals.gate_v1.screen2_report <batch-id> [--json OUT] [--dev]

Run loading, the §6 infrastructure rule (one retry, double failure drops the pair for both arms,
cap hits are normal failures), plan-based completeness and pairing all come from screen_report.py.
The batch plan is required (fail closed): only runs the plan lists, and their retries, are scored.
Any other run dir under the prefix is disclosed as unplanned and never scored. `--dev` allows a
missing plan for DEV analyses.

§5, exactly:
  - Primary: R_tok = Σ total tokens (stratum-v2) / Σ (vanilla) over matched sequence × repeat pairs.
  - U = 1 + (upper end of metrics.paired_summary's 95% total_tokens Δ% interval)/100, with each
    sequence as its bootstrap cluster (10k resamples, seed 84137).
  - Quality gate: no sequence where stratum-v2 passes fewer final-patch issues, summed over its
    matched repeats, than vanilla.
  - Wall co-gate: the ratio of sums of wall_seconds over the matched pairs.
  - Outcome classes, first that holds: incomplete batch / insufficient data (fewer than 5
    sequences with a matched pair) / quality regression / confirms a ≥60% saving (U ≤ 0.40) /
    confirms a ≥30% saving (U ≤ 0.70) / confirms a saving (U < 1.00), the last three only with
    wall ratio < 1.00 / saving not confirmed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .metrics import paired_summary
from .screen_report import BENCH, RUN_ID, cells, cost, load_run, matched, planned_cells, ratio, secondary, tok, wall

BASE, TREAT = "vanilla", "stratum-v2"
MIN_SEQUENCES = 5
CLASSES = ((0.40, "confirms a ≥60% saving"), (0.70, "confirms a ≥30% saving"))


def final_passes(run: dict) -> int:
    return sum(1 for i in (run.get("issues") or []) if (i.get("final") or {}).get("passed"))


def classify(pairs: list, incomplete: bool, dev: bool) -> dict:
    sequences = sorted({u for u, _, _ in pairs})
    out: dict = {"pairs": len(pairs), "sequences_with_pairs": len(sequences), "R_tok": ratio(pairs, tok),
                 "cost_ratio": ratio(pairs, cost), "wall_ratio": ratio(pairs, wall), "U": None,
                 "wall_interval_pct": None, "quality": {}, "bootstrap": None}
    for u in sequences:
        mine = [(b, t) for uu, b, t in pairs if uu == u]
        bp, tp = sum(final_passes(b) for b, _ in mine), sum(final_passes(t) for _, t in mine)
        out["quality"][u] = {"repeats": len(mine), "vanilla_final_passes": bp, "stratum_v2_final_passes": tp,
                             "regression": tp < bp}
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
    elif any(q["regression"] for q in out["quality"].values()):
        outcome = "quality regression"
    else:
        outcome = next((name for limit, name in CLASSES if out["U"] <= limit and wall_ok), None)
        if outcome is None:
            outcome = "confirms a saving" if out["U"] < 1.0 and wall_ok else "saving not confirmed"
    out["outcome"] = outcome
    return out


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
    report = {"prefixes": prefixes, "runs_found": len(runs), "planned_cells": len(planned), "unplanned_runs_not_scored": unplanned,
              "planned_cells_without_run": [f"{u} {v} r{rep}" for u, v, rep in missing],
              "cells_awaiting_retry": [f"{u} {v} r{rep}" for u, v, rep in awaiting],
              "dropped_pairs": {f"{u} r{rep}": why for (u, rep), why in sorted(dropped.items())},
              "protocol_deviations": deviations, "regraded_runs": [r["run"] for r in runs if r["regraded"]],
              "primary": primary | {"secondary": secondary(pairs)}, "per_sequence": per_sequence,
              "issues": {f"{u} {v} r{rep}": [{"task": i["task_id"], "snapshot": (i.get("snapshot") or {}).get("passed"),
                                              "final": (i.get("final") or {}).get("passed")} for i in (r.get("issues") or [])]
                         for (u, v, rep), r in sorted(kept.items()) if u in seqs},
              "per_run": [{k: r.get(k) for k in ("run", "unit", "variant", "repeat", "attempt", "unfinished", "passed",
                                                  "failure_class", "stop_reason", "checkpoints", "non_append")}
                          | {"scored": r["cell"] in kept and kept[r["cell"]] is r, "tokens": r["metrics"].get("total_tokens"),
                             "turns": r["metrics"].get("provider_turns"), "wall": r["metrics"].get("wall_seconds"),
                             "final_passes": final_passes(r)} for r in runs]}
    if out_path:
        Path(out_path).write_text(json.dumps(report, indent=1))
    p = report["primary"]
    fmt = lambda x: "n/a" if x is None else f"{x:.3f}"  # noqa: E731
    print(f"# Screen 2 report ({', '.join(prefixes)}){' [DEV]' if dev else ''}\n")
    print(f"**Outcome: {p['outcome']}**. R_tok {fmt(p['R_tok'])}, U (95% upper) {fmt(p['U'])}, wall ratio "
          f"{fmt(p['wall_ratio'])} (interval Δ% {p['wall_interval_pct']}), cost ratio {fmt(p['cost_ratio'])}; "
          f"{p['sequences_with_pairs']} sequences, {p['pairs']} pairs")
    print(f"Quality (final-patch issue passes, vanilla vs stratum-v2): "
          + ", ".join(f"{u} {q['vanilla_final_passes']}/{q['stratum_v2_final_passes']}" for u, q in p["quality"].items()))
    print("Per sequence: " + ", ".join(f"{u} R_tok {fmt(s['R_tok'])} wall {fmt(s['wall_ratio'])}" for u, s in per_sequence.items()))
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
