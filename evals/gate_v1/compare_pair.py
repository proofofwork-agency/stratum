"""Per-call comparison of two or more gate runs (diagnostics, not a gate verdict).

Usage: python -m evals.gate_v1.compare_pair <run_dir> [<run_dir> ...]

Everything is read from the runner's receipts (result.json, events.jsonl,
ctx-telemetry.jsonl). Nothing is recomputed from estimates. Prompt tokens per call
are the provider-reported input + cacheRead + cacheWrite.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    if not path.exists():
        return rows
    for line in path.read_text(errors="replace").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def describe(run: Path) -> dict:
    result = json.loads((run / "result.json").read_text())
    events = load_jsonl(run / "events.jsonl")
    calls = [e for e in events if e.get("kind") == "provider_response"]
    prompts = []
    outputs = []
    for e in calls:
        u = e.get("usage") or {}
        prompts.append((u.get("input") or 0) + (u.get("cacheRead") or 0) + (u.get("cacheWrite") or 0))
        outputs.append(u.get("output") or 0)
    tool_bytes: Counter = Counter()
    tool_calls: Counter = Counter()
    for e in events:
        if e.get("kind") == "tool_end":
            tool_bytes[e.get("tool_name")] += e.get("output_bytes") or 0
            tool_calls[e.get("tool_name")] += 1
    tele = load_jsonl(run / "ctx-telemetry.jsonl")
    ctx_events = [t for t in tele if t.get("kind") == "context"]
    ctx = {
        "context_events": len(ctx_events),
        "checkpoints": sum(1 for t in ctx_events if t.get("committed")),
        "max_reasoning_chars_dropped": max((t.get("reasoningCharsDropped", 0) for t in ctx_events), default=0),
        "max_evicted_result_chars": max((t.get("evictedResultChars", 0) for t in ctx_events), default=0),
        "max_evicted_arg_chars": max((t.get("evictedArgChars", 0) for t in ctx_events), default=0),
        "projections": sum(1 for t in tele if t.get("kind") == "project"),
        "projection_chars_saved": sum((t.get("charsIn", 0) - t.get("charsOut", 0)) for t in tele if t.get("kind") == "project"),
        "briefings": [t for t in tele if t.get("kind") == "briefing"],
        "errors": [t for t in tele if t.get("kind") == "error"][:5],
    }
    m = result.get("metrics", {})
    return {
        "run": run.name,
        "arm": result.get("arm"),
        "passed": (result.get("grade") or {}).get("passed"),
        "failure_class": (result.get("grade") or {}).get("failure_class"),
        "total_tokens": m.get("total_tokens"),
        "uncached_input_plus_output": m.get("uncached_input_plus_output"),
        "recomputed_cost_usd": m.get("recomputed_cost_usd"),
        "wall_seconds": m.get("wall_seconds"),
        "model_seconds": m.get("model_seconds"),
        "provider_turns": len(calls),
        "peak_prompt": max(prompts, default=0),
        "mean_prompt": round(sum(prompts) / len(prompts)) if prompts else 0,
        "first_prompt": prompts[0] if prompts else 0,
        "output_tokens": sum(outputs),
        "tool_calls": dict(tool_calls),
        "tool_output_bytes": dict(tool_bytes),
        "prompt_series_every_5th": prompts[::5],
        "ctx": ctx if tele else None,
    }


def main(argv: list[str]) -> int:
    rows = [describe(Path(p)) for p in argv]
    print(json.dumps(rows, indent=1))
    if len(rows) >= 2 and rows[0]["total_tokens"]:
        base = rows[0]
        for r in rows[1:]:
            def pct(k):
                a, b = r.get(k), base.get(k)
                return None if not a or not b else round((a - b) / b * 100, 2)
            print(f"{r['run']} vs {base['run']}: tokens {pct('total_tokens')}% | uncached {pct('uncached_input_plus_output')}% | "
                  f"cost {pct('recomputed_cost_usd')}% | wall {pct('wall_seconds')}% | turns {r['provider_turns']} vs {base['provider_turns']} | "
                  f"peak {r['peak_prompt']} vs {base['peak_prompt']} | pass {r['passed']} vs {base['passed']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
