"""Frozen replay of real OMP bugfix commits with strict original-commit grading."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from evals.omp_external_edit_pair import parse_events
from evals.persistent_grade import manifest
from stratum.oracle.docker_cases import verify

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT.parent / "oh-my-pi"
BASE = ROOT / ".stratum/omp-real-commit-replay"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-real-commit-replay-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-real-commit-replay-results.json"
WHEEL = ROOT / ".stratum/guarded-wheel-v13e/stratum_context_runtime-0.1.0-py3-none-any.whl"
BIN = ROOT / ".stratum/guarded-wheel-venv-v13e/bin/stratum"
TASKS = [
    {
        "id": "find-read-only",
        "commit": "d716bcf60ab0a2e7ece1fdf382c0d143fef1f307",
        "paths": ["packages/coding-agent/src/task/read-only-policy.ts"],
        "objective": (
            "Fix the read-only tool policy so the built-in find tool is classified as read-only. "
            "A scout agent that lists find among its tools must remain read-only; unknown or "
            "execution-tier tools must still fail closed. Edit only the named source file."
        ),
    },
    {
        "id": "account-pool-bom",
        "commit": "e705eb1aef3118073e8c43a18809f51fa9efaf81",
        "paths": ["packages/ai/src/auth-broker/discover.ts"],
        "objective": (
            "Fix account-pool loading in discover.ts so a JSON file beginning with a UTF-8 BOM "
            "can be parsed. Keep ordinary JSON behavior and existing error handling. "
            "Edit only the named source file."
        ),
    },
    {
        "id": "session-tail-assistant",
        "commit": "6d3857fda56f7283044d5fb1dc5eb594fe0937a4",
        "paths": ["packages/coding-agent/src/session/session-listing.ts"],
        "objective": (
            "Fix session status scanning in session-listing.ts so assistant markers in the tail "
            "suffix count as answered turns, even when the trailing user turn or a truncated "
            "prefix would otherwise make a session look empty. Preserve the prefix scan and "
            "other listing behavior. Edit only the named source file."
        ),
    },
    {
        "id": "lsp-abort-and-local-stdin",
        "commit": "3cba6a2e7cd5b4a5ddc08ae76d6bba1375fbebaf",
        "paths": ["packages/coding-agent/src/lsp/client.ts",
                  "packages/metaharness/agent/omp_local.py"],
        "objective": (
            "Repair two behaviors. In client.ts, queueWriteMessage must release a caller when "
            "its abort signal fires even if an earlier write is wedged, while preserving the "
            "serialized internal write queue. In omp_local.py, the local OMP command receives "
            "its prompt positionally and must close unused stdin explicitly while still sending "
            "combined JSONL output to the agent log. Edit only these two files."
        ),
    },
]
SYSTEM = "Repair the stated bug in the isolated source snapshot. Change only the named files. No project test runner is installed here. Keep the final answer brief."


def git_bytes(commit: str, path: str) -> bytes:
    return subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=EXTERNAL)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def plan_for(task: dict, expected_manifest: dict) -> dict:
    cases = []
    for index, path in enumerate(task["paths"]):
        digest = expected_manifest[path]
        code = ("from pathlib import Path; import hashlib; "
                f"print(hashlib.sha256(Path({path!r}).read_bytes()).hexdigest()=={digest!r})")
        cases.append({"name": f"commit_file_{index}", "argv": ["python", "-c", code],
                      "stdin": "", "expected_stdout": "True\n", "expected_exit": 0})
    if len(cases) == 1:
        cases.append({"name": "source_present", "argv": ["python", "-c",
                      f"from pathlib import Path; print(Path({task['paths'][0]!r}).is_file())"],
                      "stdin": "", "expected_stdout": "True\n", "expected_exit": 0})
    return {"image": "stratum-test-linux:py312-bun", "cases": cases}


def prepare() -> list[dict]:
    if RESULTS.exists():
        raise RuntimeError("Frozen commit replay already started")
    metadata = []
    for task in TASKS:
        initial = BASE / task["id"] / "initial"
        expected = BASE / task["id"] / "expected"
        initial.mkdir(parents=True, exist_ok=True)
        expected.mkdir(parents=True, exist_ok=True)
        for path in task["paths"]:
            before = git_bytes(task["commit"] + "^", path)
            after = git_bytes(task["commit"], path)
            if before == after:
                raise RuntimeError(f"Commit did not change {path}")
            for directory, data in ((initial, before), (expected, after)):
                target = directory / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        plan = BASE / task["id"] / "stratum" / "plan.json"
        save(plan, plan_for(task, manifest(expected)))
        checks = {}
        for label, candidate in (("before", initial), ("after", expected)):
            report = BASE / task["id"] / f"preflight-{label}.xml"
            report.unlink(missing_ok=True)
            checks[label] = verify(plan, report, candidate, timeout=30)
        if checks != {"before": False, "after": True}:
            raise RuntimeError(f"Commit oracle preflight failed: {task['id']} {checks}")
        metadata.append({"id": task["id"], "commit": task["commit"],
                         "paths": task["paths"],
                         "objective_sha256": sha(task["objective"].encode()),
                         "initial_manifest": manifest(initial),
                         "expected_manifest": manifest(expected),
                         "plan_sha256": sha(plan.read_bytes()),
                         "preflight": checks})
    protocol = {"schema": 1, "kind": "real_omp_bugfix_commit_replay",
                "runner_sha256": sha(Path(__file__).read_bytes()),
                "wheel_sha256": sha(WHEEL.read_bytes()),
                "product_script_sha256": sha((ROOT / "stratum/omp_guarded.mjs").read_bytes()),
                "model": "zai/glm-5.3-flash", "thinking": "low",
                "order": [[task["id"], arm] for task in TASKS for arm in ("omp", "stratum")],
                "tasks": metadata,
                "grading": "Exact changed-file bytes from the historical commit and no extra files. Alternative behaviorally correct patches can fail this strict grade and must be reported separately without changing it.",
                "scope": "Four real historical bugfixes replayed from parent-commit source snapshots; isolated source subsets, not full repository execution or global workload."}
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        save(PROTOCOL, protocol)
    return metadata


def grade(candidate: Path, expected: dict) -> dict:
    actual = manifest(candidate)
    return {"passed": actual == expected, "exact_paths": set(actual) == set(expected),
            "actual_manifest": actual, "expected_manifest": expected}


def run_task(task: dict, meta: dict, arm: str) -> dict:
    initial = BASE / task["id"] / "initial"
    repo = Path(tempfile.mkdtemp(prefix=f"stratum-commit-{task['id']}-{arm}-"))
    shutil.copytree(initial, repo, dirs_exist_ok=True)
    area = BASE / task["id"] / arm
    area.mkdir(exist_ok=True)
    (area / "candidate-path.txt").write_text(str(repo) + "\n")
    started = time.monotonic()
    if arm == "omp":
        cmd = ["omp", "--no-extensions", "--no-skills", "--no-rules", "--no-title", "--no-session",
               "--system-prompt", SYSTEM, "--model", "zai/glm-5.3-flash", "--thinking", "low",
               "--mode", "json", "--approval-mode", "yolo", "--max-time", "3m", "-p", task["objective"],
               "--tools", "read,bash,edit,write"]
        run = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=205)
        status = "omp_completed" if run.returncode == 0 else "omp_failed"
        (area / "events.jsonl").write_text(run.stdout)
        (area / "stderr.txt").write_text(run.stderr)
        usage, tools, valid = parse_events(run.stdout)
        candidate = repo
    else:
        spec = {"objective": task["objective"], "writable": task["paths"],
                "agent_model": "zai/glm-5.3-flash", "timeout": 165,
                "deadline": 220, "max_rounds": 1, "max_model_tokens": 120000}
        save(area / "spec.json", spec)
        plan = area / "plan.json"
        if sha(plan.read_bytes()) != meta["plan_sha256"]:
            raise RuntimeError("Frozen parent plan changed")
        cmd = [str(BIN), "--db", str(area / "state.sqlite"), "code", str(area / "spec.json"),
               "--root", str(repo), "--run", "commit-replay", "--plan", str(plan),
               "--oracle-timeout", "60"]
        run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=240)
        (area / "stdout.json").write_text(run.stdout)
        (area / "stderr.txt").write_text(run.stderr)
        try:
            state = json.loads(run.stdout)
        except json.JSONDecodeError:
            state = {}
        candidate = Path(state["candidate"]) if state.get("candidate") else repo
        status = state.get("status")
        raw_files = sorted((area / "coding-runs").rglob("agent-events-*.jsonl"))
        usage, tools, valid = parse_events("\n".join(p.read_text() for p in raw_files))
    elapsed = round(time.monotonic() - started, 3)
    result = grade(candidate, meta["expected_manifest"])
    return {"task": task["id"], "arm": arm,
            "success": run.returncode == 0 and valid and result["passed"],
            "exit_code": run.returncode, "status": status, "model_valid": valid,
            "usage": usage, "tool_calls": tools, "elapsed_seconds": elapsed,
            "grade": result, "candidate_path": str(candidate)}


def main() -> None:
    metadata = prepare()
    rows = []
    for task, meta in zip(TASKS, metadata):
        for arm in ("omp", "stratum"):
            print(json.dumps({"start": task["id"], "arm": arm}), flush=True)
            row = run_task(task, meta, arm)
            rows.append(row)
            save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
            print(json.dumps({"end": task["id"], "arm": arm,
                              "success": row["success"],
                              "tokens": row["usage"]["totalTokens"],
                              "seconds": row["elapsed_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
