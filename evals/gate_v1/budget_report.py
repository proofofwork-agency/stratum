"""Stratum 1.1 check (DEV): the turn budget against historical runs of the same sequences.

Usage: python -m evals.gate_v1.budget_report --batch BATCH [--rc VARIANT] [--limit 80] [--json PATH]

Applies the rules written before the batch (ds/.bench/analysis/release-1.1-check.md):
- R1: pooled final passes <= 24 of 36 keeps the budget opt-in;
- R2: every failed issue whose prior pooled pass rate is >= 0.75 is listed for a transcript check,
  with the budget events (note, block, abort) that happened in it;
- R3: in >= 90% of tasks where tool calls were blocked, the agent ends within 3 turns of the limit;
- R4 (descriptive): tokens and cost per sequence against the historical per-run means.
Historical pass rates exclude issue-runs starved by the token cap after a runaway issue 1.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from . import screen_report as S

HISTORY = {
    "vanilla": ("screen2-seq-*-vanilla-*", "release-b3-*-vanilla-*"),
    "stratum-v2": ("screen2-seq-*-stratum-v2-*",),
    "stratum-1_0": ("release-b3-*-stratum-1_0-*", "release-b2-*-stratum-1_0-*"),
}
PRIOR = ("screen2-seq-seq2-*", "pilot-v3-seq2-*", "pilot-v3lite-seq2-*", "release-b2-*", "release-b3-*")
R1_THRESHOLD = 24
RELIABLE = 0.75
BLOCK_GRACE = 3


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def scored_dirs(runs: Path, pattern: str) -> list[Path]:
    """Run directories matching a pattern; an original superseded by its -retry1 is skipped (§9)."""
    out = []
    for d in sorted(runs.glob(pattern)):
        if not d.is_dir() or not (d / "result.json").exists():
            continue
        if not d.name.endswith("-retry1") and (runs / f"{d.name}-retry1").is_dir():
            continue
        out.append(d)
    return out


def load(d: Path) -> dict:
    r = json.loads((d / "result.json").read_text())
    issues = (r.get("grade") or {}).get("issues") or []
    return {"dir": d, "run": d.name, "unit": r.get("task_id"), "stop": r.get("stop_reason"), "metrics": r.get("metrics") or {},
            "final": [bool((i.get("final") or {}).get("passed")) for i in issues],
            "turns": [(i.get("metrics") or {}).get("provider_turns") or 0 for i in issues]}


def prior_rates(runs: Path) -> dict[tuple[str, int], tuple[int, int]]:
    rates: dict[tuple[str, int], list[int]] = {}
    for pattern in PRIOR:
        for d in scored_dirs(runs, pattern):
            run = load(d)
            for k, passed in enumerate(run["final"]):
                if run["stop"] == "token_cap" and k > 0:
                    continue  # starved by the cap after a runaway earlier issue
                cell = rates.setdefault((run["unit"], k + 1), [0, 0])
                cell[0] += int(passed)
                cell[1] += 1
    return {k: (v[0], v[1]) for k, v in rates.items()}


def ms(ts: str) -> int:
    return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000)


def budget_events(d: Path) -> list[dict]:
    """Budget telemetry events mapped to the issue (1-based) in which they happened."""
    starts = [ms(e["at_utc"]) for e in read_jsonl(d / "events.jsonl") if e.get("kind") == "issue_start" and e.get("at_utc")]
    out = []
    for row in read_jsonl(d / "ctx-telemetry.jsonl"):
        if row.get("kind") != "budget":
            continue
        issue = sum(1 for s in starts if s <= row.get("t", 0)) or 1
        out.append({"issue": issue, "event": row.get("event"), "turns": row.get("turns"), "limit": row.get("limit")})
    return out


def build(bench: Path, batch: str, rc: str, limit: int) -> dict:
    runs_dir = bench / "runs"
    rc_runs = [load(d) for d in scored_dirs(runs_dir, f"{batch}-*-{rc}-r*")]
    rates = prior_rates(runs_dir)
    history = {arm: [load(d) for pattern in patterns for d in scored_dirs(runs_dir, pattern)] for arm, patterns in HISTORY.items()}
    per_run, failed_reliable, blocked_tasks = [], [], []
    for run in rc_runs:
        events = budget_events(run["dir"])
        per_run.append({"run": run["run"], "grades": "".join("P" if p else "F" for p in run["final"]), "turns": run["turns"],
                        "tokens": run["metrics"].get("total_tokens"), "stop": run["stop"], "budget": events})
        for k, passed in enumerate(run["final"], 1):
            wins, n = rates.get((run["unit"], k), (0, 0))
            if not passed and n and wins / n >= RELIABLE:
                failed_reliable.append({"run": run["run"], "issue": k, "prior": f"{wins}/{n}",
                                        "budget_events": [e for e in events if e["issue"] == k]})
        for e in events:
            if e["event"] == "block":
                turns = run["turns"][e["issue"] - 1] if e["issue"] - 1 < len(run["turns"]) else None
                blocked_tasks.append({"run": run["run"], "issue": e["issue"], "turns": turns,
                                      "compliant": turns is not None and turns <= limit + BLOCK_GRACE,
                                      "aborted": any(x["event"] == "abort" and x["issue"] == e["issue"] for x in events)})
    passes = sum(sum(r["final"]) for r in rc_runs)
    per_unit = {}
    for unit in sorted({r["unit"] for r in rc_runs}):
        mine = [r for r in rc_runs if r["unit"] == unit]
        row = {"runs": len(mine), "passes_per_run": sum(sum(r["final"]) for r in mine) / len(mine),
               "tokens_per_run": sum(r["metrics"].get("total_tokens") or 0 for r in mine) / len(mine),
               "cost_per_run": sum(r["metrics"].get("recomputed_cost_usd") or 0 for r in mine) / len(mine)}
        for arm, hist in history.items():
            h = [r for r in hist if r["unit"] == unit]
            if h:
                row[arm] = {"runs": len(h), "passes_per_run": sum(sum(r["final"]) for r in h) / len(h),
                            "tokens_per_run": sum(r["metrics"].get("total_tokens") or 0 for r in h) / len(h),
                            "cost_per_run": sum(r["metrics"].get("recomputed_cost_usd") or 0 for r in h) / len(h)}
        per_unit[unit] = row
    totals = {"rc": sum(v["tokens_per_run"] for v in per_unit.values())}
    for arm in HISTORY:
        if all(arm in v for v in per_unit.values()):
            totals[arm] = sum(v[arm]["tokens_per_run"] for v in per_unit.values())
    compliance = (sum(1 for b in blocked_tasks if b["compliant"]) / len(blocked_tasks)) if blocked_tasks else None
    return {
        "kind": "Stratum 1.1 turn-budget check (DEV; historical controls)", "batch": batch, "rc": rc, "limit": limit,
        "runs": len(rc_runs), "per_run": per_run, "per_unit": per_unit, "token_totals_per_repeat": totals,
        "R1": {"final_passes": passes, "of": sum(len(r["final"]) for r in rc_runs), "threshold": R1_THRESHOLD, "fires": passes <= R1_THRESHOLD},
        "R2": {"failed_reliable_issues": failed_reliable},
        "R3": {"blocked_tasks": blocked_tasks, "compliance": compliance, "fires": compliance is not None and compliance < 0.9},
    }


def render(rep: dict) -> str:
    lines = [f"# Stratum 1.1 turn-budget check: {rep['batch']} [DEV, historical controls]", "",
             f"{rep['runs']} runs of `{rep['rc']}` (budget {rep['limit']}).", "",
             "| run | grades | turns per issue | tokens | budget events (issue: event@turn) |", "|---|---|---|---:|---|"]
    for r in rep["per_run"]:
        ev = ", ".join(f"i{e['issue']}: {e['event']}@{e['turns']}" for e in r["budget"]) or "none"
        lines.append(f"| {r['run']} | {r['grades']} | {r['turns']} | {r['tokens']:,} | {ev} |")
    lines += ["", "| sequence | 1.1 passes/run | 1.1 tokens/run | vanilla | stratum-v2 | 1.0 |", "|---|---:|---:|---|---|---|"]
    for unit, u in rep["per_unit"].items():
        cell = lambda arm: f"{u[arm]['passes_per_run']:.1f} / {u[arm]['tokens_per_run']:,.0f} (n={u[arm]['runs']})" if arm in u else "—"
        lines.append(f"| {unit} | {u['passes_per_run']:.1f} | {u['tokens_per_run']:,.0f} | {cell('vanilla')} | {cell('stratum-v2')} | {cell('stratum-1_0')} |")
    t = rep["token_totals_per_repeat"]
    lines += ["", "Token totals per repeat (sum over sequences of per-run means): " + ", ".join(f"{k} {v:,.0f}" for k, v in t.items()),
              f"R1: {rep['R1']['final_passes']}/{rep['R1']['of']} final passes; fires (<= {rep['R1']['threshold']}): {rep['R1']['fires']}",
              f"R2: failed reliable issues: {rep['R2']['failed_reliable_issues'] or 'none'}",
              f"R3: blocked tasks: {rep['R3']['blocked_tasks'] or 'none'}; compliance: {rep['R3']['compliance']}; fires: {rep['R3']['fires']}"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bench", type=Path, default=S.BENCH)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--rc", default="stratum-1_1")
    parser.add_argument("--limit", type=int, default=80)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    rep = build(args.bench, args.batch, args.rc, args.limit)
    if args.json:
        args.json.write_text(json.dumps(rep, indent=2, default=str))
    print(render(rep), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
