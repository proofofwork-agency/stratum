"""Count exact-edit prompt syntax in local OMP logs without retaining text."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

from evals.omp_session_census import category
from stratum.exact_edits import _CLAIM, _COMPLETE, _PAIR


def exact_syntax(text: str) -> bool:
    if len(text) > 64_000 or not _COMPLETE.search(text):
        return False
    pairs = list(_PAIR.finditer(text))
    return 1 <= len(pairs) <= 20 and len(_CLAIM.findall(text)) == len(pairs)


def scan(path: Path) -> dict | None:
    cwd = ""
    current_exact = False
    counts = Counter()
    try:
        with path.open() as stream:
            for line in stream:
                event = json.loads(line)
                if event.get("type") == "session":
                    cwd = event.get("cwd") or ""
                if event.get("type") != "message":
                    continue
                message = event.get("message") or {}
                if message.get("role") == "user":
                    content = message.get("content") or []
                    text = "\n".join(block.get("text", "") for block in content
                                     if isinstance(block, dict) and block.get("type") == "text")
                    current_exact = exact_syntax(text)
                    counts["user_turns"] += 1
                    counts["syntactic_exact_turns"] += current_exact
                elif message.get("role") == "assistant":
                    usage = message.get("usage") or {}
                    cost = (usage.get("cost") or {}).get("total", 0) or 0
                    counts["provider_turns"] += 1
                    counts["logical_tokens"] += usage.get("totalTokens", 0) or 0
                    counts["estimated_cost_usd"] += cost
                    if current_exact:
                        counts["provider_turns_after_exact"] += 1
                        counts["logical_tokens_after_exact"] += usage.get("totalTokens", 0) or 0
                        counts["estimated_cost_after_exact_usd"] += cost
    except (OSError, ValueError, TypeError):
        return None
    return {"cwd": cwd, "counts": counts} if cwd and counts["provider_turns"] else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sessions", type=Path, default=Path.home() / ".omp/agent/sessions")
    parser.add_argument("--project-root", type=Path, default=Path.home() / "projects/proofofworks")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted(args.sessions.rglob("*.jsonl"))
    records = [record for path in paths if (record := scan(path)) is not None]
    project = [r for r in records if category(r, args.project_root) == "project"]
    total = Counter()
    for record in project:
        total.update(record["counts"])
    result = {"schema": 1, "kind": "local_omp_exact_prompt_syntax_census",
              "generated_utc": datetime.now(timezone.utc).isoformat(),
              "coverage": {"files_seen": len(paths), "valid_sessions": len(records),
                           "project_sessions": len(project),
                           "project_sessions_with_exact_syntax": sum(r["counts"]["syntactic_exact_turns"] > 0
                                                             for r in project)},
              "totals": {key: total[key] for key in (
                  "user_turns", "syntactic_exact_turns", "provider_turns", "provider_turns_after_exact",
                  "logical_tokens", "logical_tokens_after_exact", "estimated_cost_usd",
                  "estimated_cost_after_exact_usd")},
              "shares": {
                  "user_turns": round(total["syntactic_exact_turns"] / total["user_turns"], 6)
                  if total["user_turns"] else 0,
                  "logical_tokens": round(total["logical_tokens_after_exact"] / total["logical_tokens"], 6)
                  if total["logical_tokens"] else 0,
                  "estimated_cost": round(total["estimated_cost_after_exact_usd"] / total["estimated_cost_usd"], 6)
                  if total["estimated_cost_usd"] else 0,
              },
              "limits": [
                  "Only prompt syntax is checked; writable path count, source uniqueness, separate requirements, and verifier outcomes are unknown.",
                  "Assistant usage is attributed to the most recent user message in each log; other conversation patterns may distort this attribution.",
                  "The project group is a local convenience sample and may include historical experiments.",
                  "No prompt, source, file path, or session identifier is retained in this report.",
              ]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"coverage": result["coverage"], "totals": result["totals"],
                      "shares": result["shares"]}, indent=2))


if __name__ == "__main__":
    main()
