"""Paired long read session for OMP's native early compaction settings."""
from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "oh-my-pi/python/omp-rpc/src"))
from omp_rpc import RpcClient  # noqa: E402

AREA = ROOT / ".stratum/omp-native-compaction-pair"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-native-compaction-pair-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-native-compaction-pair-results.json"
COUNT = 18
SYSTEM = "Use the read tool to inspect the named file for each source question. Reply with only the requested value. Do not modify files. For recall questions, read again if needed."
CONFIG = "compaction:\n  enabled: true\n  thresholdTokens: 30000\n  methodOrder: [shake, soft]\n  keepRecentTokens: 8000\n  asyncEnabled: false\n"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def fixture(index: int) -> tuple[str, str, str, str]:
    name = f"module-{index:02}.ts"
    value = sha(f"native-compaction-value-{index}".encode())[:16]
    backup = sha(f"native-compaction-backup-{index}".encode())[:16]
    lines = [f"// Synthetic module {index:02}; file content is intentionally ordinary read-only evidence."]
    for line in range(1, 181):
        if line == 87:
            lines.append(f'export const VALUE_{index:02} = "{value}";')
        elif line == 143:
            lines.append(f'export const BACKUP_{index:02} = "{backup}";')
        else:
            lines.append(f"// note {line:03}: stable filler for reading context across multiple independent files.")
    return name, "\n".join(lines) + "\n", value, backup


def prepare() -> list[dict]:
    if RESULTS.exists():
        raise RuntimeError("Frozen native compaction pair already started")
    tasks = []
    for index in range(1, COUNT + 1):
        name, content, value, backup = fixture(index)
        prompt = f"Read {name} with the read tool. What is the exact string value of VALUE_{index:02}? Reply with the value only."
        tasks.append({"id": f"source-{index:02}", "prompt": prompt, "expected": value,
                      "file": name, "content": content, "backup": backup})
    for index in (1, 9, 18):
        tasks.append({"id": f"recall-backup-{index:02}",
                      "prompt": f"What is the exact BACKUP_{index:02} string in module-{index:02}.ts? Read again if needed. Reply with the value only.",
                      "expected": tasks[index - 1]["backup"]})
    manifest = [{"id": task["id"], "prompt_sha256": sha(task["prompt"].encode()),
                 "expected_sha256": sha(task["expected"].encode()),
                 **({"file_sha256": sha(task["content"].encode()), "file_bytes": len(task["content"])}
                    if "content" in task else {})} for task in tasks]
    protocol = {"schema": 1, "kind": "native_early_compaction_long_read_pair",
                "model": "zai/glm-5.3-flash", "thinking": "low", "runner_sha256": sha(Path(__file__).read_bytes()),
                "system_sha256": sha(SYSTEM.encode()), "config": CONFIG,
                "tasks": manifest, "arms": ["default", "early"],
                "order": [[i, arm] for i in range(len(tasks))
                          for arm in (("default", "early") if i % 2 == 0 else ("early", "default"))],
                "grading": "Every answer must equal the frozen source string; all turns and reported provider usage count. Three final questions require earlier file facts not requested in the original answers.",
                "scope": "Synthetic long read-only source session with 18 full-file reads and three recall questions; deliberately tests context pressure, not a representative coding workload."}
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        save(PROTOCOL, protocol)
    for arm in protocol["arms"]:
        repo = AREA / arm / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        for task in tasks:
            if "content" in task:
                (repo / task["file"]).write_text(task["content"])
        if arm == "early":
            (repo / ".omp").mkdir(exist_ok=True)
            (repo / ".omp/config.yml").write_text(CONFIG)
    return tasks


def usage(events: list) -> dict:
    messages = [event.message for event in events if event.type == "message_end"
                and event.message.get("role") == "assistant"]
    keys = ("input", "output", "cacheRead", "cacheWrite", "totalTokens")
    result = {key: sum((message.get("usage") or {}).get(key, 0) for message in messages)
              for key in keys}
    result["estimated_cost_usd"] = sum(((message.get("usage") or {}).get("cost") or {}).get("total", 0)
                                       for message in messages)
    result["provider_turns"] = len(messages)
    return result


def run_turn(client: RpcClient, task: dict, arm: str, index: int) -> dict:
    started = time.monotonic()
    turn = client.prompt_and_wait(task["prompt"], timeout=180)
    elapsed = round(time.monotonic() - started, 3)
    save(AREA / arm / f"turn-{index + 1:02}.json", {"events": [dataclasses.asdict(e) for e in turn.events]})
    answer = (turn.assistant_text or "").strip().strip("`\"' ")
    tools = [event.tool_name for event in turn.events if event.type == "tool_execution_start"]
    kinds = [event.type for event in turn.events]
    return {"turn": index + 1, "task": task["id"], "arm": arm,
            "passed": answer == task["expected"], "answer_sha256": sha(answer.encode()),
            "expected_sha256": sha(task["expected"].encode()),
            "usage": usage(turn.events), "tool_calls": tools,
            "event_types": {kind: kinds.count(kind) for kind in set(kinds)},
            "elapsed_seconds": elapsed}


def main() -> None:
    tasks = prepare()
    rows = []
    clients = {}
    try:
        for arm in ("default", "early"):
            client = RpcClient(model="zai/glm-5.3-flash", thinking="low", no_session=True,
                               no_skills=True, no_rules=True, no_title=True, tools=("read",),
                               extra_args=("--no-extensions", "--system-prompt", SYSTEM,
                                           "--approval-mode", "yolo"),
                               cwd=AREA / arm / "repo", request_timeout=180)
            client.__enter__()
            clients[arm] = client
        order = json.loads(PROTOCOL.read_text())["order"]
        for index, arm in order:
            task = tasks[index]
            print(json.dumps({"start": task["id"], "arm": arm}), flush=True)
            row = run_turn(clients[arm], task, arm, index)
            rows.append(row)
            save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
            print(json.dumps({"end": task["id"], "arm": arm, "passed": row["passed"],
                              "tokens": row["usage"]["totalTokens"],
                              "seconds": row["elapsed_seconds"]}), flush=True)
    finally:
        for client in clients.values():
            client.__exit__(None, None, None)


if __name__ == "__main__":
    main()
