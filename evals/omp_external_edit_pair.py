"""Paired external OMP edit fixtures: full OMP agent versus installed Stratum."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import time

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT.parent / "oh-my-pi/packages/typescript-edit-benchmark/fixtures.tar.gz"
WHEEL = ROOT / ".stratum/guarded-wheel-v4/stratum_context_runtime-0.1.0-py3-none-any.whl"
BIN = ROOT / ".stratum/guarded-wheel-venv-v2/bin/stratum"
BASE = ROOT / ".stratum/omp-external-edit-pair"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-external-edit-pair-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-external-edit-pair-results.json"
IDS = (
    "identifier-identifier-multi-edit-003",
    "identifier-identifier-multi-edit-008",
    "structural-swap-if-else-003",
    "structural-wrap-redundant-if-004",
    "structural-move-distant-block-005",
    "structural-remove-case-label-008",
    "multi-composite-multi-edit-007",
    "multi-composite-multi-edit-016",
)
SYSTEM = ("Edit the requested TypeScript source to satisfy the user's exact edit instructions. "
          "Inspect the file, make the complete change, and finish briefly. Change only the named source file.")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def fixture(tar: tarfile.TarFile, task_id: str) -> dict:
    prefix = f"fixtures/{task_id}/"
    members = [m for m in tar.getmembers() if m.name.startswith(prefix) and m.isfile()]
    files = {m.name[len(prefix):]: tar.extractfile(m).read() for m in members}
    inputs = {k[len("input/"):]: v for k, v in files.items() if k.startswith("input/")}
    expected = {k[len("expected/"):]: v for k, v in files.items() if k.startswith("expected/")}
    if len(inputs) != 1 or inputs.keys() != expected.keys() or "prompt.md" not in files:
        raise RuntimeError(f"Unsupported external task: {task_id}")
    name = next(iter(inputs))
    if "/" in name or not name.endswith(".ts"):
        raise RuntimeError("Only a simple TypeScript file is supported")
    meta = json.loads(files["metadata.json"])
    if meta.get("difficulty") not in {"hard", "nightmare"}:
        raise RuntimeError("Selection includes a non-long task")
    return {"id": task_id, "name": name, "prompt": files["prompt.md"].decode().strip(),
            "input": inputs[name], "expected": expected[name], "difficulty": meta["difficulty"],
            "mutation": meta.get("mutation_type")}


def prepare() -> list[dict]:
    with tarfile.open(ARCHIVE, "r:gz") as tar:
        tasks = [fixture(tar, task_id) for task_id in IDS]
    order = [[task["id"], arm] for i, task in enumerate(tasks)
             for arm in (("off", "on") if i % 2 == 0 else ("on", "off"))]
    protocol = {
        "schema": 1, "kind": "external_omp_edit_precision_paired", "model": "zai/glm-5.3-flash",
        "thinking": "low", "archive_sha256": sha(ARCHIVE.read_bytes()),
        "wheel_sha256": sha(WHEEL.read_bytes()), "product_script_sha256": sha((ROOT / "stratum/omp_guarded.mjs").read_bytes()),
        "runner_sha256": sha(Path(__file__).read_bytes()), "system_off": SYSTEM,
        "task_ids": list(IDS), "order": order,
        "task_manifest": [{"id": t["id"], "difficulty": t["difficulty"], "mutation": t["mutation"],
                           "source": t["name"], "input_sha256": sha(t["input"]),
                           "expected_sha256": sha(t["expected"]), "input_bytes": len(t["input"]),
                           "input_lines": t["input"].count(b"\n"), "prompt_sha256": sha(t["prompt"].encode())}
                          for t in tasks],
        "on": "Installed Stratum wheel guarded OMP SDK agent, external parent Docker exact-file oracle, at most two rounds",
        "off": "Full OMP 18.2.9 CLI, read/bash/edit/write, same model and task prompt, 3-minute limit",
        "grading": "Exact final file bytes match the external fixture expected output; no changed/extra files.",
        "meter": "Sum all assistant message_end totalTokens including cache reads; also report input, output, cache, cost, provider turns and wall time.",
        "scope": "Eight external OMP-authored single-file edit precision fixtures, 200+ lines; not representative long repository sessions.",
    }
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs; do not overwrite it")
    else:
        save(PROTOCOL, protocol)
    return tasks


def parse_events(raw: str) -> tuple[dict, list[str], bool]:
    messages = []
    tools = []
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "message_end" and event.get("message", {}).get("role") == "assistant":
            messages.append(event["message"])
        if event.get("type") == "tool_execution_start":
            tools.append(event.get("toolName"))
    keys = ("input", "output", "cacheRead", "cacheWrite", "totalTokens")
    usage = {k: sum((m.get("usage") or {}).get(k, 0) for m in messages) for k in keys}
    usage["estimated_cost_usd"] = sum(((m.get("usage") or {}).get("cost") or {}).get("total", 0)
                                      for m in messages)
    usage["provider_turns"] = len(messages)
    valid = bool(messages) and all(m.get("provider") == "zai" and m.get("model") == "glm-5.3-flash"
                                   and all(k in (m.get("usage") or {}) for k in keys) for m in messages)
    return usage, tools, valid


def workspace(task: dict, arm: str) -> tuple[Path, Path]:
    area = BASE / task["id"] / arm
    candidate = area / "task"
    candidate.mkdir(parents=True, exist_ok=True)
    source = candidate / task["name"]
    if not source.exists():
        source.write_bytes(task["input"])
    elif source.read_bytes() != task["input"]:
        raise RuntimeError("Candidate changed before run")
    return area, candidate


def grade(task: dict, candidate: Path) -> dict:
    present = {p.relative_to(candidate).as_posix(): sha(p.read_bytes())
               for p in candidate.rglob("*") if p.is_file() and ".stratum" not in p.relative_to(candidate).parts}
    expected = {task["name"]: sha(task["expected"])}
    return {"passed": present == expected, "actual_manifest": present, "expected_manifest": expected}


def run_off(task: dict) -> dict:
    area, candidate = workspace(task, "off")
    cmd = ["omp", "--no-extensions", "--no-skills", "--no-rules", "--no-title", "--no-session",
           "--system-prompt", SYSTEM, "--model", "zai/glm-5.3-flash", "--thinking", "low",
           "--mode", "json", "--approval-mode", "yolo", "--max-time", "3m", "-p", task["prompt"],
           "--tools", "read,bash,edit,write"]
    started = time.monotonic()
    run = subprocess.run(cmd, cwd=candidate, capture_output=True, text=True, timeout=205)
    elapsed = round(time.monotonic() - started, 3)
    (area / "events.jsonl").write_text(run.stdout)
    (area / "stderr.txt").write_text(run.stderr)
    usage, tools, valid = parse_events(run.stdout)
    verdict = grade(task, candidate)
    return {"task": task["id"], "arm": "off", "success": run.returncode == 0 and valid and verdict["passed"],
            "exit_code": run.returncode, "model_valid": valid, "grade": verdict, "usage": usage,
            "tool_calls": tools, "elapsed_seconds": elapsed,
            "raw": str((area / "events.jsonl").relative_to(ROOT))}


def run_on(task: dict) -> dict:
    area, candidate = workspace(task, "on")
    expected_hash = sha(task["expected"])
    plan = {"image": "stratum-test-linux:py312-bun", "cases": [
        {"name": "expected_hash", "argv": ["python", "-c",
             f"import hashlib;print(hashlib.sha256(open({task['name']!r},'rb').read()).hexdigest())"],
         "stdin": "", "expected_stdout": expected_hash + "\n", "expected_exit": 0},
        {"name": "expected_size", "argv": ["python", "-c",
             f"import os;print(os.stat({task['name']!r}).st_size)"],
         "stdin": "", "expected_stdout": str(len(task["expected"])) + "\n", "expected_exit": 0},
    ]}
    spec = {"objective": task["prompt"], "writable": [task["name"]], "agent_model": "zai/glm-5.3-flash",
            "timeout": 165, "deadline": 390, "max_rounds": 2, "max_model_tokens": 120000}
    save(area / "plan.json", plan)
    save(area / "spec.json", spec)
    cmd = [str(BIN), "--db", str(area / "state.sqlite"), "code", str(area / "spec.json"),
           "--root", str(candidate), "--run", task["id"], "--plan", str(area / "plan.json")]
    started = time.monotonic()
    run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=400)
    elapsed = round(time.monotonic() - started, 3)
    (area / "stdout.json").write_text(run.stdout)
    (area / "stderr.txt").write_text(run.stderr)
    try:
        state = json.loads(run.stdout)
    except json.JSONDecodeError:
        state = {}
    target = Path(state["candidate"]) if state.get("candidate") else candidate
    verdict = grade(task, target)
    raw_files = sorted((area / "coding-runs").rglob("agent-events-*.jsonl"))
    merged = "\n".join(p.read_text() for p in raw_files)
    usage, tools, valid = parse_events(merged)
    return {"task": task["id"], "arm": "on",
            "success": run.returncode == 0 and state.get("status") == "verified_candidate" and
                       valid and verdict["passed"], "exit_code": run.returncode,
            "status": state.get("status"), "model_valid": valid, "grade": verdict, "usage": usage,
            "tool_calls": tools, "elapsed_seconds": elapsed,
            "raw": [str(p.relative_to(ROOT)) for p in raw_files],
            "state": str((area / "stdout.json").relative_to(ROOT))}


def main() -> None:
    tasks = prepare()
    rows = json.loads(RESULTS.read_text())["rows"] if RESULTS.exists() else []
    done = {(r["task"], r["arm"]) for r in rows}
    for i, task in enumerate(tasks):
        for arm in (("off", "on") if i % 2 == 0 else ("on", "off")):
            if (task["id"], arm) in done:
                continue
            print(json.dumps({"start": task["id"], "arm": arm}), flush=True)
            result = run_off(task) if arm == "off" else run_on(task)
            rows.append(result)
            save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
            print(json.dumps({"end": task["id"], "arm": arm, "success": result["success"],
                              "tokens": result["usage"]["totalTokens"],
                              "seconds": result["elapsed_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
