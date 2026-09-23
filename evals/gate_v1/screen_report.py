"""Held-out screen report (screen protocol §5 and §9). Written and hashed BEFORE unblinding.

Usage: python -m evals.gate_v1.screen_report <run-prefix> [<run-prefix> ...] [--json OUT] [--dev]

Reads every run dir under ds/.bench/runs/<prefix>*: result.json, plus regrade.json if present
(disclosed), run-config.json and ctx-telemetry.jsonl. When a prefix is a batch id, the batch plan
(.bench/batches/<batch>-plan.json) fixes the expected cells. A planned cell without any run, or an
infrastructure failure whose retry has not run yet, makes the report refuse to classify (`--dev`
only discloses it, for DEV analyses of partial batches).

Nothing is excluded except by the §9 infrastructure rule:
  - an infrastructure attempt is a run that ended in `infra_error` (a model or provider error
    without a cap hit, or a grading crash) or a run dir without result.json (the runner died);
  - a cap hit (turns, tokens, cost, wall) is a normal failure (`timeout`), never infrastructure,
    and a regrade cannot turn a capped or errored run into a pass (the runner's own rule);
  - a cell (unit × arm × repeat) gets at most one retry (`<run>-retry1`) and is scored on its first
    valid attempt among the original and that retry;
  - a cell whose original and retry both failed on infrastructure is infra-incomplete, and then the
    whole unit × repeat pair is dropped for ALL arms, with disclosure;
  - any other attempt (a retry after a valid result, a second retry) is a protocol deviation: it is
    disclosed and never scored.

Single-task units:
  - Primary: R_tok = Σ total_tokens(stratum-v2) / Σ total_tokens(vanilla) over matched
    unit × repeat pairs.
  - Target (all must hold): R_tok ≤ 0.40; no unit where stratum-v2 passes fewer repeats than
    vanilla; cost ratio ≤ 1.00; wall ratio < 1.00.
  - Uncertainty: task-cluster bootstrap (10k, seed 84137) via metrics.paired_summary.
  - Secondary: the same ratios vs rtk; peak and mean prompt tokens; agent-session, provider,
    tool and background-wait seconds; uncached input + output.
Sequences are a separate secondary endpoint, never pooled into the primary.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from .metrics import paired_summary

BENCH = Path(__file__).resolve().parents[3] / ".bench"
BASE, TREAT, RTK = "vanilla", "stratum-v2", "rtk"
TARGET_R_TOK = 0.40
INFRA = "infra_error"
CAPS = {"wall_cap", "turn_cap", "token_cap", "cost_cap"}
RUN_ID = re.compile(r"^(?P<base>.+)-r(?P<rep>\d+)(?:-retry(?P<retry>\d+))?$")


def planned_cells(prefixes: list[str]) -> dict[str, tuple[str, str, int]]:
    """Base run id -> (unit, variant, repeat) for every run a batch planned."""
    planned = {}
    for prefix in prefixes:
        batch = prefix.rstrip("-")
        plan = BENCH / "batches" / f"{batch}-plan.json"
        if not plan.exists():
            continue
        for e in json.loads(plan.read_text()):
            arm = json.loads(Path(e["arm"]).read_text())
            unit, variant = Path(e["task"]).name, arm.get("variant") or arm["name"]
            planned[f"{batch}-{unit}-{variant}-r{e['repeat']}"] = (unit, variant, int(e["repeat"]))
    return planned


def load_run(rd: Path, planned: dict) -> dict:
    m = RUN_ID.match(rd.name)
    rep = int(m.group("rep")) if m else 0
    cfg = json.loads((rd / "run-config.json").read_text()) if (rd / "run-config.json").exists() else {}
    seq = cfg.get("sequence")
    cell = planned.get(f"{m.group('base')}-r{rep}") if m else None
    if cell is None and cfg:
        cell = (Path(seq).parent.name if seq else Path(cfg["task"]).name, cfg.get("variant"), rep)
    run = {"run": rd.name, "cell": cell, "unit": cell and cell[0], "variant": cell and cell[1], "repeat": rep,
           "attempt": int(m.group("retry") or 0) if m else 0, "sequence": bool(seq), "unfinished": False,
           "regraded": False, "stop_reason": None, "metrics": {}, "issues": None,
           "prefix_requests": 0, "non_append": 0, "checkpoints": 0}
    if not (rd / "result.json").exists():
        return run | {"unfinished": True, "passed": False, "failure_class": INFRA}
    r = json.loads((rd / "result.json").read_text())
    grade = r.get("grade") or {}
    passed, failure, issues = bool(r.get("passed")), grade.get("failure_class"), grade.get("issues")
    if (rd / "regrade.json").exists():
        g = json.loads((rd / "regrade.json").read_text())["regrade"]
        passed, failure, run["regraded"] = bool(g.get("passed")), g.get("failure_class"), True
        issues = g.get("issues", issues)
    if r.get("stop_reason") or r.get("model_error"):
        passed, failure = False, "timeout" if r.get("stop_reason") in CAPS else INFRA
    tel = rd / "ctx-telemetry.jsonl"
    lines = tel.read_text().splitlines() if tel.exists() else []
    prefix_rows = [json.loads(x) for x in lines if '"kind":"prefix"' in x]
    return run | {"passed": passed, "failure_class": failure, "stop_reason": r.get("stop_reason"),
                  "metrics": r.get("metrics", {}), "issues": issues,
                  "prefix_requests": len(prefix_rows),
                  "non_append": sum(1 for x in prefix_rows[1:] if not x.get("appendOnly")),
                  "checkpoints": sum(1 for x in lines if '"committed":true' in x)}


def cells(runs: list[dict], planned: dict) -> tuple[dict, dict, list[str], list[tuple], list[tuple]]:
    """Score each cell on its first valid attempt among the original and one retry (§9)."""
    by_cell: dict[tuple, list[dict]] = defaultdict(list)
    for r in runs:
        if r["cell"] is not None:
            by_cell[r["cell"]].append(r)
    missing = sorted(set(planned.values()) - set(by_cell))
    chosen, dropped, deviations, awaiting = {}, {}, [], []
    for cell, attempts in sorted(by_cell.items()):
        attempts.sort(key=lambda x: x["attempt"])
        valid = [x for x in attempts if x["attempt"] <= 1 and x["failure_class"] != INFRA]
        extra = [x["run"] for x in attempts if x["attempt"] > 1 or (valid and x["attempt"] > valid[0]["attempt"])]
        if extra:
            deviations.append(f"{cell[0]} {cell[1]} r{cell[2]}: attempts outside §9, not scored: {', '.join(extra)}")
        if valid:
            chosen[cell] = valid[0]
        elif any(x["attempt"] == 1 for x in attempts):
            dropped[(cell[0], cell[2])] = "infra-incomplete"
        else:
            # Only a retry that also fails makes a cell infra-incomplete; until then the batch is unfinished.
            awaiting.append(cell)
            dropped.setdefault((cell[0], cell[2]), "infrastructure failure awaiting its retry")
    for u, _, rep in missing:
        dropped.setdefault((u, rep), "planned cell without a run")
    kept = {k: v for k, v in chosen.items() if (k[0], k[2]) not in dropped}
    return kept, dropped, deviations, missing, awaiting


def matched(kept: dict, units: set[str], base: str, treat: str) -> list[tuple[str, dict, dict]]:
    return [(u, kept[(u, base, rep)], row) for (u, v, rep), row in sorted(kept.items())
            if v == treat and u in units and (u, base, rep) in kept]


def ratio(pairs: list, key) -> float | None:
    b = sum(key(x) for _, x, _ in pairs)
    return sum(key(y) for _, _, y in pairs) / b if b else None


tok = lambda r: r["metrics"].get("total_tokens", 0)  # noqa: E731
cost = lambda r: r["metrics"].get("recomputed_cost_usd", 0.0)  # noqa: E731
wall = lambda r: r["metrics"].get("wall_seconds", 0.0)  # noqa: E731
timing = lambda name: lambda r: (r["metrics"].get("timing") or {}).get(name)  # noqa: E731
SECONDARY_SUMS = {"model_seconds": lambda r: r["metrics"].get("model_seconds"),
                  "provider_seconds": timing("provider_latency_seconds"), "tool_seconds": timing("tool_seconds"),
                  "background_wait_seconds": timing("background_wait_seconds"),
                  "uncached_input_plus_output": lambda r: r["metrics"].get("uncached_input_plus_output")}
SECONDARY_MEANS = {"peak_prompt_tokens": lambda r: r["metrics"].get("peak_prompt_tokens"),
                   "mean_prompt_tokens": lambda r: r["metrics"].get("mean_prompt_tokens")}


def secondary(pairs: list) -> dict:
    """Per-arm sums (seconds, uncached tokens) and means (prompt sizes) over matched pairs; None if any run lacks the field."""
    out = {}
    for name, get in {**SECONDARY_SUMS, **SECONDARY_MEANS}.items():
        b, t = [get(x) for _, x, _ in pairs], [get(y) for _, _, y in pairs]
        if not pairs or any(v is None for v in b + t):
            out[name] = None
            continue
        agg = (lambda xs: sum(xs) / len(xs)) if name in SECONDARY_MEANS else sum
        out[name] = {"baseline": agg(b), "treatment": agg(t), "ratio": agg(t) / agg(b) if agg(b) else None}
    return out


def main(argv: list[str]) -> int:
    out = argv[argv.index("--json") + 1] if "--json" in argv else None
    dev = "--dev" in argv
    prefixes = [a for a in argv if not a.startswith("--") and a != out]
    planned = planned_cells(prefixes)
    runs = [load_run(rd, planned) for prefix in prefixes for rd in sorted((BENCH / "runs").glob(f"{prefix}*"))]
    kept, dropped, deviations, missing, awaiting = cells(runs, planned)
    single = {u for (u, _, _), r in kept.items() if not r["sequence"]}
    seqs = {u for (u, _, _), r in kept.items() if r["sequence"]}

    report: dict = {"prefixes": prefixes, "runs_found": len(runs), "planned_cells": len(planned),
                    "planned_cells_without_run": [f"{u} {v} r{rep}" for u, v, rep in missing],
                    "cells_awaiting_retry": [f"{u} {v} r{rep}" for u, v, rep in awaiting],
                    "unfinished_runs": [r["run"] for r in runs if r["unfinished"]],
                    "dropped_pairs": {f"{u} r{rep}": why for (u, rep), why in sorted(dropped.items())},
                    "protocol_deviations": deviations, "regraded_runs": [r["run"] for r in runs if r["regraded"]]}
    pairs = matched(kept, single, BASE, TREAT)
    r_tok, r_cost, r_wall = ratio(pairs, tok), ratio(pairs, cost), ratio(pairs, wall)
    quality = {}
    for u in sorted({u for u, _, _ in pairs}):
        mine = [(b, t) for uu, b, t in pairs if uu == u]
        bp, tp = sum(b["passed"] for b, _ in mine), sum(t["passed"] for _, t in mine)
        quality[u] = {"repeats": len(mine), "vanilla_passes": bp, "stratum_v2_passes": tp, "regression": tp < bp}
    q_ok = not any(q["regression"] for q in quality.values())
    held = r_cost is not None and r_cost <= 1.0 and r_wall is not None and r_wall < 1.0
    if (missing or awaiting) and not dev:
        outcome = (f"not classified: incomplete batch ({len(missing)} planned cells without a run, "
                   f"{len(awaiting)} awaiting an infrastructure retry)")
    elif r_tok is None:
        outcome = "no data"
    elif not q_ok:
        outcome = "quality regression"
    elif r_tok <= TARGET_R_TOK and held:
        outcome = "meets target"
    elif r_tok < 1.0 and held:
        outcome = "reduction below target"
    elif r_tok < 1.0:
        outcome = "reduction, but the cost or wall co-gate failed"
    else:
        outcome = "no reduction"
    rows = [{"task_id": u, "arm": arm, "passed": r["passed"], "metrics": r["metrics"]}
            for u, b, t in pairs for arm, r in ((BASE, b), (TREAT, t))]
    try:
        boot = paired_summary(rows, BASE, TREAT)
    except ValueError as exc:
        boot = {"error": str(exc)}
    report["primary"] = {"pairs": len(pairs), "R_tok": r_tok, "cost_ratio": r_cost, "wall_ratio": r_wall,
                         "quality": quality, "quality_ok": q_ok, "outcome": outcome, "bootstrap": boot,
                         "secondary": secondary(pairs)}
    rtk_pairs = matched(kept, single, RTK, TREAT)
    report["secondary_vs_rtk"] = {"pairs": len(rtk_pairs), "R_tok": ratio(rtk_pairs, tok), "cost_ratio": ratio(rtk_pairs, cost),
                                  "wall_ratio": ratio(rtk_pairs, wall), "secondary": secondary(rtk_pairs)}
    seq_pairs = matched(kept, seqs, BASE, TREAT)
    graded = lambda g: None if g.get("failure_class") == INFRA else g.get("passed")  # noqa: E731 (None: grading crashed)
    seq_issues = {f"{u} {v} r{rep}": [{"task": i["task_id"], "snapshot": graded(i["snapshot"]),
                                       "final": graded(i["final"])} for i in r["issues"]]
                  for (u, v, rep), r in sorted(kept.items()) if u in seqs and r.get("issues")}
    report["sequences"] = {"pairs": len(seq_pairs), "R_tok": ratio(seq_pairs, tok), "cost_ratio": ratio(seq_pairs, cost),
                           "wall_ratio": ratio(seq_pairs, wall), "secondary": secondary(seq_pairs), "issues": seq_issues}
    report["per_run"] = [{k: r.get(k) for k in ("run", "unit", "variant", "repeat", "attempt", "unfinished", "passed",
                                                 "failure_class", "regraded", "stop_reason", "prefix_requests",
                                                 "non_append", "checkpoints")}
                         | {"scored": r["cell"] in kept and kept[r["cell"]] is r,
                            "tokens": r["metrics"].get("total_tokens"), "turns": r["metrics"].get("provider_turns"),
                            "cost": r["metrics"].get("recomputed_cost_usd"), "wall": r["metrics"].get("wall_seconds"),
                            "peak_prompt": r["metrics"].get("peak_prompt_tokens"),
                            "background_wait": (r["metrics"].get("timing") or {}).get("background_wait_seconds")}
                         for r in runs]
    if out:
        Path(out).write_text(json.dumps(report, indent=1))
    p = report["primary"]
    fmt = lambda x: "n/a" if x is None else f"{x:.3f}"  # noqa: E731
    print(f"# Screen report ({', '.join(prefixes)}){' [DEV]' if dev else ''}\n")
    print(f"**Outcome: {p['outcome']}**. R_tok {fmt(p['R_tok'])} (target ≤ {TARGET_R_TOK}), cost ratio {fmt(p['cost_ratio'])}, "
          f"wall ratio {fmt(p['wall_ratio'])}, quality ok: {p['quality_ok']} ({p['pairs']} pairs)")
    if isinstance(boot, dict) and "cluster_bootstrap_95pct" in boot:
        print(f"Task-cluster bootstrap 95% (Δ%): {boot['cluster_bootstrap_95pct']}")
    for name, s in p["secondary"].items():
        if s:
            print(f"- {name}: vanilla {s['baseline']:.1f}, stratum-v2 {s['treatment']:.1f} (ratio {fmt(s['ratio'])})")
    print(f"vs rtk: R_tok {fmt(report['secondary_vs_rtk']['R_tok'])} ({report['secondary_vs_rtk']['pairs']} pairs)")
    print(f"Sequences: R_tok {fmt(report['sequences']['R_tok'])} ({report['sequences']['pairs']} pairs)")
    print(f"Planned cells without a run: {report['planned_cells_without_run'] or 'none'}; "
          f"awaiting a retry: {report['cells_awaiting_retry'] or 'none'}; "
          f"dropped pairs: {report['dropped_pairs'] or 'none'}; unfinished runs: {report['unfinished_runs'] or 'none'}; "
          f"protocol deviations: {deviations or 'none'}; regraded: {report['regraded_runs'] or 'none'}\n")
    print("| run | scored | pass | fail class | tokens | turns | cost $ | wall s | bg wait s | peak prompt | ckpt | non-append |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in report["per_run"]:
        bg = "-" if r["background_wait"] is None else f"{r['background_wait']:.0f}"
        print(f"| {r['run']} | {r['scored']} | {r['passed']} | {r['failure_class'] or ''} | {r['tokens']} | {r['turns']} | "
              f"{fmt(r['cost'])} | {(r['wall'] or 0):.0f} | {bg} | {r['peak_prompt']} | {r['checkpoints']} | {r['non_append']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
