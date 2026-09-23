"""Summarize a DEV batch from run receipts (DEV evidence only; never a gate claim).

Usage: python -m evals.gate_v1.dev_summary <batch-id> [--baseline vanilla]

Reads ds/.bench/runs/<batch-id>-* result.json files. Groups by task and variant, and
reports per cell: n, passes, tokens (list/median/sum), turns, recomputed cost, provider
latency, tool time and first prompt. Per variant it reports ratio-of-sums vs the baseline
over tasks where both have results, using matched repeats only.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

BENCH = Path(__file__).resolve().parents[3] / ".bench"


def load(batch: str) -> list[dict]:
    rows = []
    for rd in sorted((BENCH / "runs").glob(f"{batch}-*")):
        rf = rd / "result.json"
        if not rf.exists():
            continue
        r = json.loads(rf.read_text())
        m = r.get("metrics", {})
        ev = [json.loads(l) for l in (rd / "events.jsonl").read_text().splitlines() if l.strip()] if (rd / "events.jsonl").exists() else []
        calls = [e for e in ev if e.get("kind") == "provider_response"]
        first = (calls[0]["usage"]["input"] + calls[0]["usage"]["cacheRead"]) if calls else None
        rep = int(rd.name.rsplit("-r", 1)[-1]) if "-r" in rd.name else 0
        passed = bool(r.get("passed"))
        regraded = False
        if (rd / "regrade.json").exists():  # grader-bug fix (see regrade.py); original result.json untouched
            passed = bool(json.loads((rd / "regrade.json").read_text())["regrade"].get("passed"))
            regraded = True
        rows.append({
            "run": rd.name, "task": r.get("task_id"), "variant": r.get("variant") or r.get("arm"), "repeat": rep,
            "passed": passed, "regraded": regraded, "tokens": m.get("total_tokens", 0), "turns": m.get("provider_turns", 0),
            "cost": m.get("recomputed_cost_usd", 0.0), "wall": m.get("wall_seconds", 0.0),
            "provider_s": (m.get("timing") or {}).get("provider_latency_seconds"),
            "tool_s": (m.get("timing") or {}).get("tool_seconds"),
            "median_call_s": (m.get("timing") or {}).get("median_provider_latency_seconds"),
            "first_prompt": first, "uncached": m.get("uncached_input_plus_output", 0),
            "peak_prompt": m.get("peak_prompt_tokens"), "mean_prompt": m.get("mean_prompt_tokens"),
        })
    return rows


def main(argv: list[str]) -> int:
    batch = argv[0]
    baseline = argv[argv.index("--baseline") + 1] if "--baseline" in argv else "vanilla"
    rows = load(batch)
    cells: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        cells[(r["task"], r["variant"])].append(r)
    print(f"# DEV summary for batch {batch} ({len(rows)} completed runs; DEV evidence only)\n")
    print("| task | variant | n | pass | tokens (each) | turns | cost $ | provider s | tool s | median call s | first prompt |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for (task, variant), rs in sorted(cells.items()):
        rs.sort(key=lambda x: x["repeat"])
        fmt = lambda k, f="{:.0f}": "/".join(f.format(x[k]) if x[k] is not None else "-" for x in rs)
        rg = "*" if any(x["regraded"] for x in rs) else ""
        print(f"| {task} | {variant} | {len(rs)} | {sum(x['passed'] for x in rs)}/{len(rs)}{rg} | {fmt('tokens')} | {fmt('turns')} | "
              f"{fmt('cost', '{:.4f}')} | {fmt('provider_s')} | {fmt('tool_s')} | {fmt('median_call_s', '{:.1f}')} | {fmt('first_prompt')} |")
    if any(r["regraded"] for r in rows):
        print("\n`*` = pass/fail from regrade.json (grader-bug fix for the `<bundle>` placeholder; original receipts unchanged)")
    variants = sorted({v for (_, v) in cells} - {baseline})
    print("\n## Ratio-of-sums vs baseline (matched task×repeat pairs only)\n")
    for v in variants:
        pairs = []
        for (task, var), rs in cells.items():
            if var != v:
                continue
            base = {x["repeat"]: x for x in cells.get((task, baseline), [])}
            for x in rs:
                if x["repeat"] in base:
                    pairs.append((base[x["repeat"]], x))
        if not pairs:
            continue
        def ros(k):
            b = sum(p[0][k] or 0 for p in pairs)
            t = sum(p[1][k] or 0 for p in pairs)
            return f"{(t - b) / b * 100:+.1f}%" if b else "n/a"
        passes = f"{sum(p[1]['passed'] for p in pairs)}/{len(pairs)} vs {sum(p[0]['passed'] for p in pairs)}/{len(pairs)}"
        print(f"- **{v}** ({len(pairs)} pairs): tokens {ros('tokens')}, uncached {ros('uncached')}, cost {ros('cost')}, "
              f"turns {ros('turns')}, provider time {ros('provider_s')}, tool time {ros('tool_s')}, wall {ros('wall')}; pass {passes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
