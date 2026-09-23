"""Summarize local OMP session usage without retaining prompts or file contents.

This is workload discovery, not an on/off Stratum evaluation. Session logs may
contain retries and eval runs, so the report records exclusions and coverage.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


TOOLS = {"read", "grep", "bash", "edit", "write"}


def parse_session(path: Path) -> dict | None:
    record = {
        "id": hashlib.sha256(str(path).encode()).hexdigest()[:16],
        "cwd": "", "date": "", "user_turns": 0, "provider_turns": 0,
        "tokens": Counter(), "cost": Counter(), "tools": Counter(), "models": Counter(),
    }
    try:
        with path.open() as stream:
            for line in stream:
                event = json.loads(line)
                if event.get("type") == "session":
                    record["cwd"] = event.get("cwd") or ""
                    record["date"] = (event.get("timestamp") or "")[:10]
                if event.get("type") != "message":
                    continue
                message = event.get("message") or {}
                if message.get("role") == "user":
                    record["user_turns"] += 1
                elif message.get("role") == "assistant":
                    record["provider_turns"] += 1
                    record["models"][f"{message.get('provider')}/{message.get('model')}"] += 1
                    usage = message.get("usage") or {}
                    for name in ("input", "output", "cacheRead", "cacheWrite", "totalTokens"):
                        record["tokens"][name] += usage.get(name, 0) or 0
                    cost = usage.get("cost") or {}
                    for name in ("input", "output", "cacheRead", "cacheWrite", "total"):
                        record["cost"][name] += cost.get(name, 0) or 0
                    for block in message.get("content") or []:
                        if isinstance(block, dict) and block.get("type") == "toolCall":
                            record["tools"][block.get("name") or "unknown"] += 1
    except (OSError, ValueError, TypeError):
        return None
    return record if record["cwd"] and record["provider_turns"] else None


def category(record: dict, project_root: Path) -> str:
    cwd = Path(record["cwd"])
    if "/.stratum/" in str(cwd) or cwd.name.startswith("stratum-omp-adapter-"):
        return "stratum_evaluation"
    if str(cwd).startswith("/tmp/") or cwd.name.startswith("sdk-general-agent-pilot"):
        return "temporary"
    if not str(cwd).startswith(str(project_root) + "/"):
        return "outside_project_root"
    return "project"


def summarize(records: list[dict]) -> dict:
    totals = Counter({name: 0 for name in
                      ("sessions", "user_turns", "provider_turns", "input", "output",
                       "cacheRead", "cacheWrite", "totalTokens")})
    tools = Counter()
    models = Counter()
    costs = Counter()
    projects = defaultdict(lambda: Counter())
    for record in records:
        totals["sessions"] += 1
        totals["user_turns"] += record["user_turns"]
        totals["provider_turns"] += record["provider_turns"]
        totals.update(record["tokens"])
        costs.update(record["cost"])
        tools.update(record["tools"])
        models.update(record["models"])
        project = Path(record["cwd"]).name
        projects[project]["sessions"] += 1
        projects[project]["totalTokens"] += record["tokens"]["totalTokens"]
        projects[project]["user_turns"] += record["user_turns"]
    ranked = sorted((r["tokens"]["totalTokens"] for r in records), reverse=True)
    logical_total = sum(ranked)
    return {
        "totals": dict(totals),
        "estimated_cost_usd": {name: round(costs[name], 6) for name in
                               ("input", "output", "cacheRead", "cacheWrite", "total")},
        "tools": dict(tools.most_common()),
        "models": dict(models.most_common()),
        "projects": {k: dict(v) for k, v in sorted(projects.items(), key=lambda kv: -kv[1]["totalTokens"])},
        "tool_session_counts": {
            name: sum(bool(r["tools"][name]) for r in records) for name in sorted(TOOLS)
        },
        "sessions_with_edit_or_write": sum(bool(r["tools"]["edit"] or r["tools"]["write"]) for r in records),
        "sessions_with_no_tools": sum(not sum(r["tools"].values()) for r in records),
        "logical_token_share_by_top_sessions": {
            str(n): round(sum(ranked[:n]) / logical_total, 6) if logical_total else 0
            for n in (1, 5, 10, 28, 56) if n <= len(ranked)
        },
        "token_percentiles_per_session": {
            str(p): sorted(r["tokens"]["totalTokens"] for r in records)[min(len(records) - 1, int((len(records) - 1) * p / 100))]
            for p in (0, 25, 50, 75, 90, 99, 100)
        } if records else {},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sessions", type=Path, default=Path.home() / ".omp/agent/sessions")
    parser.add_argument("--project-root", type=Path, default=Path.home() / "projects/proofofworks")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted(args.sessions.rglob("*.jsonl"))
    parsed = [parse_session(path) for path in paths]
    valid = [row for row in parsed if row is not None]
    groups = {name: [r for r in valid if category(r, args.project_root) == name]
              for name in ("project", "stratum_evaluation", "temporary", "outside_project_root")}
    result = {
        "schema": 1, "kind": "local_omp_workload_census",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "coverage": {"files_seen": len(paths), "valid_sessions": len(valid),
                     "invalid_or_empty": len(paths) - len(valid)},
        "groups": {name: summarize(rows) for name, rows in groups.items()},
        "limits": [
            "Logs are a local convenience sample, not a population-wide workload.",
            "Session content and task outcomes are not inspected or retained.",
            "Usage is OMP-reported logical tokens; repeated retries and cached reads count.",
            "The project group may include historical experiments outside the Stratum eval directory.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"coverage": result["coverage"],
                      "project": result["groups"]["project"]["totals"],
                      "tools": result["groups"]["project"]["tools"]}, indent=2))


if __name__ == "__main__":
    main()
