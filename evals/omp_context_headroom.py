"""Quantify logical-token headroom from recorded cache-read usage only.

These are arithmetic upper bounds, not a feasible context policy or measured
on/off saving. No prompt or tool content is retained.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

from evals.omp_session_census import category


CAPS = (8_000, 16_000, 32_000, 64_000, 96_000, 128_000)


def scan(path: Path) -> dict | None:
    cwd = ""
    usage = []
    try:
        with path.open() as stream:
            for line in stream:
                event = json.loads(line)
                if event.get("type") == "session":
                    cwd = event.get("cwd") or ""
                if event.get("type") == "message" and (event.get("message") or {}).get("role") == "assistant":
                    counters = event["message"].get("usage") or {}
                    usage.append((counters.get("cacheRead", 0) or 0,
                                  counters.get("totalTokens", 0) or 0))
    except (OSError, ValueError, TypeError):
        return None
    return {"cwd": cwd, "usage": usage} if cwd and usage else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sessions", type=Path, default=Path.home() / ".omp/agent/sessions")
    parser.add_argument("--project-root", type=Path, default=Path.home() / "projects/proofofworks")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted(args.sessions.rglob("*.jsonl"))
    records = [record for path in paths if (record := scan(path)) is not None]
    project = [r for r in records if category(r, args.project_root) == "project"]
    totals = Counter()
    for record in project:
        for cache, logical in record["usage"]:
            totals["provider_turns"] += 1
            totals["cache_read_tokens"] += cache
            totals["logical_tokens"] += logical
            for cap in CAPS:
                totals[f"excess_{cap}"] += max(0, cache - cap)
    logical = totals["logical_tokens"]
    result = {"schema": 1, "kind": "local_omp_cache_read_cap_arithmetic_headroom",
              "generated_utc": datetime.now(timezone.utc).isoformat(),
              "coverage": {"files_seen": len(paths), "project_sessions": len(project)},
              "totals": {key: totals[key] for key in ("provider_turns", "cache_read_tokens", "logical_tokens")},
              "hypothetical_caps": {str(cap): {
                  "excess_cache_read_tokens": totals[f"excess_{cap}"],
                  "share_of_all_logical_tokens": round(totals[f"excess_{cap}"] / logical, 6) if logical else 0}
                  for cap in CAPS},
              "limits": [
                  "This subtracts each observed cache-read count above a cap and assumes zero retries, zero quality loss, unchanged uncached tokens and zero cache disruption; those assumptions are untested and generally unrealistic.",
                  "Provider-reported cache-read tokens are not identical to old tool-result tokens; this is only theoretical headroom, not a measured saving.",
                  "The local project sample may include historical experiments; no prompt or source content is retained.",
              ]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"totals": result["totals"],
                      "hypothetical_caps": result["hypothetical_caps"]}, indent=2))


if __name__ == "__main__":
    main()
