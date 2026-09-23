"""Ten previously unused exact-snippet edits: persistent OMP vs installed v19."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "oh-my-pi/python/omp-rpc/src"))
from omp_rpc import RpcClient  # noqa: E402
from evals import omp_external_edit_pair as bench  # noqa: E402
from evals.omp_v10_lines_holdout import fixture  # noqa: E402
from evals.persistent_grade import manifest, edit_grade, cumulative_grade  # noqa: E402

BASE = ROOT / ".stratum/omp-v19-persistent-exact"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-v19-persistent-exact-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-v19-persistent-exact-results.json"
WHEEL = ROOT / ".stratum/guarded-wheel-v19/stratum_context_runtime-0.1.0-py3-none-any.whl"
BIN = ROOT / ".stratum/guarded-wheel-venv-v19/bin/stratum"
IDS = (
    "regex-swap-regex-quantifier-001",
    "access-remove-optional-chain-001",
    "operator-swap-increment-decrement-001",
    "operator-swap-equality-001",
    "operator-remove-negation-001",
    "duplicate-duplicate-line-flip-002",
    "operator-swap-logical-001",
    "duplicate-duplicate-line-flip-005",
    "operator-swap-nullish-001",
    "duplicate-duplicate-line-flip-006",
)

SYSTEM = ("Edit only the named TypeScript source to satisfy the user's exact instructions. "
          "Read relevant code, make the complete change, and keep the final answer short.")


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def prepare() -> list[dict]:
    with tarfile.open(bench.ARCHIVE, "r:gz") as archive:
        tasks = [fixture(archive, task_id) for task_id in IDS]
    if len({t["name"] for t in tasks}) != len(tasks):
        raise RuntimeError("Session task files must be distinct")
    protocol = {
        "schema": 1, "kind": "ten_turn_exact_snippet_persistent_coding_session",
        "model": "zai/glm-5.3-flash", "thinking": "low",
        "archive_sha256": bench.sha(bench.ARCHIVE.read_bytes()),
        "wheel_sha256": bench.sha(WHEEL.read_bytes()),
        "product_script_sha256": bench.sha((ROOT / "stratum/omp_guarded.mjs").read_bytes()),
        "runner_sha256": bench.sha(Path(__file__).read_bytes()),
        "rpc_client_sha256": bench.sha((ROOT.parent / "oh-my-pi/python/omp-rpc/src/omp_rpc/client.py").read_bytes()),
        "task_ids": list(IDS),
        "task_manifest": [{"id": t["id"], "source": t["name"], "difficulty": t["difficulty"],
                           "input_sha256": bench.sha(t["input"]), "expected_sha256": bench.sha(t["expected"]),
                           "input_bytes": len(t["input"]), "prompt_sha256": bench.sha(t["prompt"].encode())}
                          for t in tasks],
        "off": "One persistent OMP RPC process with read/bash/edit/write across five user turns; no session save.",
        "on": "Ten installed Stratum v19 code runs on one evolving repo, fresh model context per turn, parent Docker exact-file oracle, explicit promotion.",
        "grading": "Each target edit exact independent of previous misses; all other tracked files unchanged. Cumulative full repo state reported separately; all attempts retained.",
        "meter": "All assistant message_end usage including cache reads; input/output/cache/cost/turns/time separately.",
        "scope": "All ten previously unused fixtures where the local exact-pair syntax parser applies uniquely, selected without checking expected output; one persistent repo, single-file turns.",
    }
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen persistent-session protocol differs")
    else:
        save(PROTOCOL, protocol)
    for arm in ("off", "on"):
        area = BASE / arm
        area.mkdir(parents=True, exist_ok=True)
        pointer = area / "repo-path.txt"
        if pointer.exists():
            repo = Path(pointer.read_text().strip())
        else:
            repo = Path(tempfile.mkdtemp(prefix=f"stratum-persistent-{arm}-"))
            pointer.write_text(str(repo) + "\n")
        for task in tasks:
            path = repo / task["name"]
            if not path.exists():
                path.write_bytes(task["input"])
            elif not RESULTS.exists() and path.read_bytes() != task["input"]:
                raise RuntimeError("Session repo changed before first turn")
    return tasks


def repo_for(arm: str) -> Path:
    return Path((BASE / arm / "repo-path.txt").read_text().strip())


def cumulative(tasks: list[dict], index: int, actual: dict) -> bool:
    original = {t["name"]: bench.sha(t["input"]) for t in tasks}
    expected = {t["name"]: bench.sha(t["expected"]) for t in tasks}
    return cumulative_grade(actual, original, expected,
                            {task["name"] for task in tasks[:index + 1]})


def event_usage(events: list) -> tuple[dict, list[str], bool]:
    messages = [e.message for e in events if e.type == "message_end" and e.message.get("role") == "assistant"]
    keys = ("input", "output", "cacheRead", "cacheWrite", "totalTokens")
    usage = {k: sum((m.get("usage") or {}).get(k, 0) for m in messages) for k in keys}
    usage["estimated_cost_usd"] = sum(((m.get("usage") or {}).get("cost") or {}).get("total", 0)
                                      for m in messages)
    usage["provider_turns"] = len(messages)
    tools = [e.tool_name for e in events if e.type == "tool_execution_start"]
    valid = bool(messages) and all(m.get("provider") == "zai" and m.get("model") == "glm-5.3-flash"
                                   and all(k in (m.get("usage") or {}) for k in keys) for m in messages)
    return usage, tools, valid


def run_off(client: RpcClient, tasks: list[dict], index: int) -> dict:
    task = tasks[index]
    repo = repo_for("off")
    before = manifest(repo)
    started = time.monotonic()
    turn = client.prompt_and_wait(task["prompt"], timeout=190)
    elapsed = round(time.monotonic() - started, 3)
    raw = BASE / "off" / f"turn-{index + 1}.json"
    save(raw, {"events": [dataclasses.asdict(e) for e in turn.events]})
    usage, tools, valid = event_usage(turn.events)
    history = client.get_messages()
    first_present = any(
        m.get("role") == "user" and any(c.get("type") == "text" and tasks[0]["prompt"] in c.get("text", "")
                                        for c in m.get("content", []))
        for m in history
    )
    after = manifest(repo)
    verdict = edit_grade(before, after, task["name"], bench.sha(task["expected"]))
    return {"turn": index + 1, "task": task["id"], "arm": "off",
            "success": valid and first_present and verdict["passed"], "model_valid": valid,
            "first_user_present": first_present, "history_count": len(history),
            "grade": verdict, "cumulative_passed": cumulative(tasks, index, after),
            "usage": usage, "tool_calls": tools, "elapsed_seconds": elapsed,
            "raw": str(raw.relative_to(ROOT))}


def run_on(tasks: list[dict], index: int) -> dict:
    task = tasks[index]
    area = BASE / "on" / f"turn-{index + 1}"
    area.mkdir(parents=True, exist_ok=True)
    repo = repo_for("on")
    before = manifest(repo)
    plan = {"image": "stratum-test-linux:py312-bun", "cases": [
        {"name": "expected_hash", "argv": ["python", "-c",
             f"import hashlib;print(hashlib.sha256(open({task['name']!r},'rb').read()).hexdigest())"],
         "stdin": "", "expected_stdout": bench.sha(task["expected"]) + "\n", "expected_exit": 0},
        {"name": "expected_size", "argv": ["python", "-c",
             f"import os;print(os.stat({task['name']!r}).st_size)"],
         "stdin": "", "expected_stdout": str(len(task["expected"])) + "\n", "expected_exit": 0},
    ]}
    spec = {"objective": task["prompt"], "writable": [task["name"]], "agent_model": "zai/glm-5.3-flash",
            "timeout": 165, "deadline": 390, "max_rounds": 2, "max_model_tokens": 120000}
    save(area / "plan.json", plan)
    save(area / "spec.json", spec)
    db = area / "state.sqlite"
    cmd = [str(BIN), "--db", str(db), "code", str(area / "spec.json"),
           "--root", str(repo), "--run", f"persistent-edit-{index + 1}", "--plan", str(area / "plan.json")]
    started = time.monotonic()
    run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=400)
    (area / "stdout.json").write_text(run.stdout)
    (area / "stderr.txt").write_text(run.stderr)
    try:
        state = json.loads(run.stdout)
    except json.JSONDecodeError:
        state = {}
    candidate = Path(state["candidate"]) if state.get("candidate") else repo
    candidate_verdict = edit_grade(before, manifest(candidate), task["name"],
                                   bench.sha(task["expected"]))
    promoted = {}
    if state.get("status") == "verified_candidate" and candidate_verdict["passed"]:
        done = subprocess.run([str(BIN), "--db", str(db), "apply-candidate", f"persistent-edit-{index + 1}"],
                              cwd=ROOT, capture_output=True, text=True, timeout=60)
        if done.returncode == 0:
            promoted = json.loads(done.stdout)
    elapsed = round(time.monotonic() - started, 3)
    raw_files = sorted((area / "coding-runs").rglob("agent-events-*.jsonl"))
    merged = "\n".join(p.read_text() for p in raw_files)
    if not raw_files and state.get("deterministic_prepass", {}).get("verified"):
        usage = {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0,
                 "totalTokens": 0, "estimated_cost_usd": 0, "provider_turns": 0}
        tools, valid = [], True
    else:
        usage, tools, valid = bench.parse_events(merged)
    after = manifest(repo)
    verdict = edit_grade(before, after, task["name"], bench.sha(task["expected"]))
    return {"turn": index + 1, "task": task["id"], "arm": "on",
            "success": run.returncode == 0 and valid and promoted.get("status") == "applied" and verdict["passed"],
            "exit_code": run.returncode, "status": state.get("status"), "promoted": promoted.get("status"),
            "model_valid": valid, "grade": verdict, "candidate_grade": candidate_verdict,
            "deterministic_prepass": state.get("deterministic_prepass"),
            "cumulative_passed": cumulative(tasks, index, after),
            "usage": usage, "tool_calls": tools, "elapsed_seconds": elapsed,
            "raw": [str(p.relative_to(ROOT)) for p in raw_files],
            "state": str((area / "stdout.json").relative_to(ROOT))}


def main() -> None:
    tasks = prepare()
    if RESULTS.exists():
        raise RuntimeError("Persistent session cannot be resumed safely; previous receipts retained")
    rows = []
    with RpcClient(model="zai/glm-5.3-flash", thinking="low", no_session=True,
                   no_skills=True, no_rules=True, no_title=True,
                   tools=("read", "bash", "edit", "write"),
                   extra_args=("--no-extensions", "--system-prompt", SYSTEM, "--approval-mode", "yolo"),
                   cwd=repo_for("off"), request_timeout=190) as client:
        for i, task in enumerate(tasks):
            for arm in (("off", "on") if i % 2 == 0 else ("on", "off")):
                print(json.dumps({"start": i + 1, "task": task["id"], "arm": arm}), flush=True)
                row = run_off(client, tasks, i) if arm == "off" else run_on(tasks, i)
                rows.append(row)
                save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
                print(json.dumps({"end": i + 1, "arm": arm, "success": row["success"],
                                  "tokens": row["usage"]["totalTokens"],
                                  "seconds": row["elapsed_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
