"""Provider-event accounting and paired Gate v1 summaries."""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from statistics import mean
from typing import Any


USAGE_FIELDS = ("input", "output", "cacheRead", "cacheWrite", "totalTokens")


def price_rates(price: dict[str, Any], model_key: str) -> dict[str, float]:
    """Accept the frozen catalog snapshot and older synthetic fixture format."""
    if "models" in price:
        model = price["models"].get(model_key)
        if not isinstance(model, dict):
            raise ValueError(f"Model missing from price snapshot: {model_key}")
        return {key: float(model[key]) for key in USAGE_FIELDS[:-1]}
    rates = price["rates_usd_per_million"]
    return {key: float(rates[key]) for key in USAGE_FIELDS[:-1]}


def output_bytes(result: Any) -> int:
    if not isinstance(result, dict):
        return 0
    total = 0
    for block in result.get("content", []) or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            total += len(str(block.get("text", "")).encode("utf-8"))
        elif block.get("type") == "image":
            total += len(str(block.get("data", ""))) * 3 // 4
    return total


def timing_breakdown(records: list[dict[str, Any]], started_utc: str | None = None) -> dict[str, float]:
    """Split in-session time into provider latency and tool execution, from event timestamps.

    "provider_latency_seconds" is elapsed NON-TOOL time per response: time since the previous
    tool_end, provider_response or issue_start marker. It includes OMP-internal overhead
    (request building, extension hooks), not only network/provider time. Tool time = tool_start→tool_end per call, and overlapping
    parallel tools are counted once (union of intervals). Anything not covered is "other".
    """
    from datetime import datetime

    def ts(value: str) -> float:
        return datetime.fromisoformat(value).timestamp()

    events = sorted((r for r in records if r.get("at_utc")), key=lambda r: r["at_utc"])
    if not events:
        return {"provider_latency_seconds": 0.0, "tool_seconds": 0.0, "responses": 0}
    start = ts(started_utc) if started_utc else ts(events[0]["at_utc"])
    last = start
    latency = 0.0
    latencies: list[float] = []
    open_tools: dict[str, float] = {}
    intervals: list[tuple[float, float]] = []
    background = 0.0
    bg_since: float | None = None
    for e in events:
        t = ts(e["at_utc"])
        if e.get("kind") == "issue_start":
            last = t  # time before an issue's prompt (snapshots, grading prep) is not model time
            continue
        if e.get("kind") == "message" and e.get("role") not in ("toolResult", "user"):
            # An injected follow-up (e.g. a finished background job): the wait before it was tool time.
            if bg_since is not None:
                background += max(0.0, t - bg_since)
                bg_since = None
            last = t
            continue
        if e.get("kind") == "provider_response":
            latencies.append(max(0.0, t - last))
            latency += max(0.0, t - last)
            last = t
        elif e.get("kind") == "tool_start":
            open_tools[e.get("tool_call_id", "")] = t
        elif e.get("kind") == "tool_end":
            begun = open_tools.pop(e.get("tool_call_id", ""), None)
            if begun is not None:
                intervals.append((begun, t))
            if e.get("backgrounded"):
                bg_since = t
            last = max(last, t)
    merged: list[list[float]] = []
    for a, b in sorted(intervals):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    tool = sum(b - a for a, b in merged)
    latencies.sort()
    median = latencies[len(latencies) // 2] if latencies else 0.0
    return {"provider_latency_seconds": round(latency, 3), "tool_seconds": round(tool, 3),
            "background_wait_seconds": round(background, 3),
            "responses": len(latencies), "median_provider_latency_seconds": round(median, 3),
            "max_provider_latency_seconds": round(latencies[-1], 3) if latencies else 0.0}


def summarize_events(records: list[dict[str, Any]], price: dict[str, Any], context_window: int,
                     model_key: str = "zai/glm-5.3-flash") -> dict[str, Any]:
    responses = [r for r in records if r.get("kind") == "provider_response"]
    usage = {key: sum(int(r["usage"].get(key, 0) or 0) for r in responses) for key in USAGE_FIELDS}
    mismatches = [r["index"] for r in responses if int(r["usage"].get("totalTokens", 0) or 0) != sum(int(r["usage"].get(k, 0) or 0) for k in ("input", "output", "cacheRead", "cacheWrite"))]
    rates = price_rates(price, model_key)
    recomputed = sum(usage[k] * float(rates[k]) for k in ("input", "output", "cacheRead", "cacheWrite")) / 1_000_000
    model_mismatches = [r["index"] for r in responses
                        if f"{r.get('provider')}/{r.get('model')}" != model_key]
    prompts = [sum(int(r["usage"].get(k, 0) or 0) for k in ("input", "cacheRead", "cacheWrite")) for r in responses]
    starts = [r for r in records if r.get("kind") == "tool_start"]
    ends = [r for r in records if r.get("kind") == "tool_end"]
    return {
        "provider_turns": len(responses), "usage": usage,
        "uncached_input_plus_output": usage["input"] + usage["output"],
        "reported_cost_usd": sum(float(r.get("reported_cost_usd", 0) or 0) for r in responses),
        "recomputed_cost_usd": recomputed,
        "usage_mismatch_response_indexes": mismatches,
        "model_mismatch_response_indexes": model_mismatches,
        "peak_prompt_tokens": max(prompts, default=0),
        "mean_prompt_tokens": mean(prompts) if prompts else 0,
        "peak_context_fill": max(prompts, default=0) / context_window,
        "mean_context_fill": (mean(prompts) if prompts else 0) / context_window,
        "tool_calls_by_name": dict(Counter(r["tool_name"] for r in starts)),
        "tool_calls": len(starts),
        "tool_output_bytes": sum(int(r.get("output_bytes", 0)) for r in ends),
        "tool_results": len(ends),
    }


def paired_summary(rows: list[dict[str, Any]], baseline: str, treatment: str, seed: int = 84137, samples: int = 10_000) -> dict[str, Any]:
    by_task: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        by_task[row["task_id"]][row["arm"]].append(row)
    tasks = sorted(k for k, arms in by_task.items() if arms.get(baseline) and arms.get(treatment))
    if not tasks:
        raise ValueError("No matched task pairs")
    for task in tasks:
        if len(by_task[task][baseline]) != len(by_task[task][treatment]):
            raise ValueError(f"Unbalanced arm repetitions for {task}")

    def totals(chosen: list[str], metric: str) -> tuple[float, float]:
        base = sum(sum(float(r["metrics"][metric]) for r in by_task[t][baseline]) for t in chosen)
        treat = sum(sum(float(r["metrics"][metric]) for r in by_task[t][treatment]) for t in chosen)
        return base, treat

    def delta(chosen: list[str], metric: str) -> float | None:
        base, treat = totals(chosen, metric)
        return 100 * (treat - base) / base if base else None

    rng = random.Random(seed)
    intervals = {}
    point = {}
    for metric in ("total_tokens", "recomputed_cost_usd", "wall_seconds"):
        point[metric] = delta(tasks, metric)
        draws = [delta([rng.choice(tasks) for _ in tasks], metric) for _ in range(samples)]
        valid = sorted(x for x in draws if x is not None)
        intervals[metric] = [valid[int(0.025 * (len(valid) - 1))], valid[int(0.975 * (len(valid) - 1))]] if valid else None
    table = []
    for task in tasks:
        b, t = totals([task], "total_tokens")
        table.append({"task_id": task, "baseline_tokens": b, "treatment_tokens": t,
                      "token_delta_pct": 100 * (t - b) / b if b else None,
                      "baseline_pass": [r["passed"] for r in by_task[task][baseline]],
                      "treatment_pass": [r["passed"] for r in by_task[task][treatment]]})
    return {"baseline": baseline, "treatment": treatment, "task_count": len(tasks),
            "seed": seed, "bootstrap_samples": samples, "ratio_of_sums_delta_pct": point,
            "cluster_bootstrap_95pct": intervals, "per_task": table}
