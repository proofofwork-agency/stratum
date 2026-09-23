"""Measure local OMP tool-result sizes without retaining source or prompts."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from evals.omp_session_census import category


THRESHOLDS = (512, 2048, 8192, 32768)


def scan(path: Path) -> dict | None:
    cwd = ""
    tools = defaultdict(Counter)
    seen = set()
    try:
        with path.open() as stream:
            for line in stream:
                event = json.loads(line)
                if event.get("type") == "session":
                    cwd = event.get("cwd") or ""
                if event.get("type") != "message":
                    continue
                message = event.get("message") or {}
                if message.get("role") != "toolResult":
                    continue
                name = message.get("toolName") or "unknown"
                length = sum(len(block.get("text", "")) for block in message.get("content") or []
                             if isinstance(block, dict) and block.get("type") == "text")
                counts = tools[name]
                counts["results"] += 1
                counts["characters"] += length
                for threshold in THRESHOLDS:
                    if length > threshold:
                        counts[f"results_over_{threshold}"] += 1
                        counts[f"characters_over_{threshold}"] += length
                if length > 512:
                    blocks = [block.get("text", "") for block in message.get("content") or []
                              if isinstance(block, dict) and block.get("type") == "text"]
                    key = (name, hashlib.sha256("\0".join(blocks).encode()).digest())
                    if key in seen:
                        counts["duplicate_results_over_512"] += 1
                        counts["duplicate_characters_over_512"] += length
                    seen.add(key)
    except (OSError, ValueError, TypeError):
        return None
    return {"cwd": cwd, "tools": tools} if cwd else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sessions", type=Path, default=Path.home() / ".omp/agent/sessions")
    parser.add_argument("--project-root", type=Path, default=Path.home() / "projects/proofofworks")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted(args.sessions.rglob("*.jsonl"))
    records = [record for path in paths if (record := scan(path)) is not None]
    project = [r for r in records if category(r, args.project_root) == "project"]
    totals = defaultdict(Counter)
    for record in project:
        for name, counts in record["tools"].items():
            totals[name].update(counts)
    all_chars = sum(counts["characters"] for counts in totals.values())
    result = {"schema": 1, "kind": "local_omp_tool_result_size_census",
              "generated_utc": datetime.now(timezone.utc).isoformat(),
              "coverage": {"files_seen": len(paths), "valid_sessions": len(records),
                           "project_sessions": len(project)},
              "total_tool_result_characters": all_chars,
              "tools": {name: dict(counts) for name, counts in
                        sorted(totals.items(), key=lambda item: -item[1]["characters"])},
              "read_plus_grep_character_share": round(
                  (totals["read"]["characters"] + totals["grep"]["characters"]) / all_chars, 6)
              if all_chars else 0,
              "read_plus_grep_exact_duplicate_character_share": round(
                  (totals["read"]["duplicate_characters_over_512"] +
                   totals["grep"]["duplicate_characters_over_512"]) /
                  (totals["read"]["characters_over_512"] +
                   totals["grep"]["characters_over_512"]), 6)
              if (totals["read"]["characters_over_512"] +
                  totals["grep"]["characters_over_512"]) else 0,
              "limits": [
                  "Character counts are not tokens and do not account for repeated context replay or prompt caching.",
                  "This is a local convenience sample and may include historical experiments.",
                  "No prompt, tool-result text, file path, or session identifier is retained in this report.",
              ]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"coverage": result["coverage"],
                      "total_tool_result_characters": all_chars,
                      "read_plus_grep_character_share": result["read_plus_grep_character_share"],
                      "read": result["tools"].get("read"), "grep": result["tools"].get("grep")}, indent=2))


if __name__ == "__main__":
    main()
