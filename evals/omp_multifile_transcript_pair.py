"""Two-file OMP transcript repair with common public tests and hidden grading."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evals.omp_external_edit_pair import parse_events  # noqa: E402
from evals.persistent_grade import manifest  # noqa: E402
from stratum.oracle.docker_cases import verify  # noqa: E402

BASE = ROOT / ".stratum/omp-multifile-pilot"
INITIAL = BASE / "initial"
PUBLIC = BASE / "public-plan.json"
HIDDEN = BASE / "hidden-plan.json"
BIN = ROOT / ".stratum/guarded-wheel-venv-v2/bin/stratum"
WHEEL = ROOT / ".stratum/guarded-wheel-v6/stratum_context_runtime-0.1.0-py3-none-any.whl"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-multifile-transcript-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-multifile-transcript-results.json"
FILES = ("jsonl.ts", "transcript-poll.ts", "smoke.ts")
WRITABLE = ("jsonl.ts", "transcript-poll.ts")
OBJECTIVE = (
    "Repair incremental transcript polling in jsonl.ts and transcript-poll.ts. "
    "A partial JSONL line must be retained and prepended to the next chunk. "
    "A frame-level host error must stop polling and surface its message. "
    "A null reply remains retryable; complete lines and session-header filtering must keep working. "
    "Edit only jsonl.ts and transcript-poll.ts; preserve their exported APIs and leave smoke.ts unchanged. "
    "Public check: bun smoke.ts."
)
SYSTEM = "Fix the stated source behavior. You may run bun smoke.ts. Change only jsonl.ts and transcript-poll.ts. Keep the final answer brief."


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")


def prepare() -> tuple[Path, Path]:
    for path in (INITIAL, PUBLIC, HIDDEN, WHEEL):
        if not path.exists():
            raise RuntimeError(f"Missing frozen fixture: {path}")
    original = manifest(INITIAL)
    if set(original) != set(FILES):
        raise RuntimeError("Initial source manifest changed")
    protocol = {
        "schema": 1, "kind": "omp_external_two_file_transcript_repair",
        "model": "zai/glm-5.3-flash", "thinking": "low",
        "runner_sha256": sha(Path(__file__)),
        "wheel_sha256": sha(WHEEL),
        "initial_manifest": original,
        "public_plan_sha256": sha(PUBLIC),
        "hidden_plan_sha256": sha(HIDDEN),
        "objective": OBJECTIVE, "system_off": SYSTEM,
        "off": "OMP CLI 18.2.9, read/bash/edit/write, public smoke available",
        "on": "Installed Stratum v6, exact writable paths, parent Docker public plan, two rounds",
        "grading": "Parent-owned hidden Docker command cases after each arm plus exact protected-file manifest; hidden plan unavailable to model.",
        "primary": "Both hidden-correct outcomes, all-attempt logical tokens, cache/input/output, estimated cost and wall time.",
        "scope": "One externally sourced two-module behavior repair with two injected regressions; pilot, not a broad workload.",
    }
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        save(PROTOCOL, protocol)
    if RESULTS.exists():
        raise RuntimeError("Paired pilot already started")
    repos = []
    for arm in ("off", "on"):
        (BASE / arm).mkdir(parents=True, exist_ok=True)
        repo = Path(tempfile.mkdtemp(prefix=f"stratum-multifile-{arm}-"))
        for name in FILES:
            (repo / name).write_bytes((INITIAL / name).read_bytes())
        repos.append(repo)
    return repos[0], repos[1]


def hidden_grade(repo: Path, arm: str, initial: dict) -> dict:
    report = BASE / arm / "hidden.xml"
    passed = verify(HIDDEN, report, repo, timeout=60)
    actual = manifest(repo)
    protected = actual.get("smoke.ts") == initial["smoke.ts"]
    exact_paths = set(actual) == set(initial)
    return {"passed": passed and protected and exact_paths,
            "cases_passed": passed, "protected_unchanged": protected,
            "exact_paths": exact_paths, "report": str(report.relative_to(ROOT)),
            "actual_manifest": actual}


def run_off(repo: Path, initial: dict) -> dict:
    cmd = ["omp", "--no-extensions", "--no-skills", "--no-rules", "--no-title", "--no-session",
           "--system-prompt", SYSTEM, "--model", "zai/glm-5.3-flash", "--thinking", "low",
           "--mode", "json", "--approval-mode", "yolo", "--max-time", "3m", "-p", OBJECTIVE,
           "--tools", "read,bash,edit,write"]
    started = time.monotonic()
    run = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=205)
    elapsed = round(time.monotonic() - started, 3)
    raw = BASE / "off" / "events.jsonl"
    raw.write_text(run.stdout)
    (BASE / "off" / "stderr.txt").write_text(run.stderr)
    usage, tools, valid = parse_events(run.stdout)
    grade = hidden_grade(repo, "off", initial)
    return {"arm": "off", "success": run.returncode == 0 and valid and grade["passed"],
            "exit_code": run.returncode, "model_valid": valid,
            "usage": usage, "tool_calls": tools, "elapsed_seconds": elapsed,
            "grade": grade, "raw": str(raw.relative_to(ROOT))}


def run_on(repo: Path, initial: dict) -> dict:
    area = BASE / "on"
    spec = {"objective": OBJECTIVE, "writable": list(WRITABLE),
            "agent_model": "zai/glm-5.3-flash", "timeout": 165,
            "deadline": 390, "max_rounds": 2, "max_model_tokens": 120000}
    save(area / "spec.json", spec)
    db = area / "state.sqlite"
    cmd = [str(BIN), "--db", str(db), "code", str(area / "spec.json"),
           "--root", str(repo), "--run", "multifile-transcript",
           "--plan", str(PUBLIC)]
    started = time.monotonic()
    run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=400)
    elapsed = round(time.monotonic() - started, 3)
    (area / "stdout.json").write_text(run.stdout)
    (area / "stderr.txt").write_text(run.stderr)
    try:
        state = json.loads(run.stdout)
    except json.JSONDecodeError:
        state = {}
    candidate = Path(state["candidate"]) if state.get("candidate") else repo
    grade = hidden_grade(candidate, "on", initial)
    raw_files = sorted((area / "coding-runs").rglob("agent-events-*.jsonl"))
    merged = "\n".join(path.read_text() for path in raw_files)
    usage, tools, valid = parse_events(merged)
    return {"arm": "on", "success": run.returncode == 0 and valid and
            state.get("status") == "verified_candidate" and grade["passed"],
            "exit_code": run.returncode, "status": state.get("status"),
            "model_valid": valid, "usage": usage, "tool_calls": tools,
            "elapsed_seconds": elapsed, "grade": grade,
            "state": str((area / "stdout.json").relative_to(ROOT)),
            "raw": [str(path.relative_to(ROOT)) for path in raw_files]}


def main() -> None:
    off, on = prepare()
    initial = manifest(INITIAL)
    rows = []
    for arm, repo in (("off", off), ("on", on)):
        print(json.dumps({"start": arm}), flush=True)
        row = run_off(repo, initial) if arm == "off" else run_on(repo, initial)
        rows.append(row)
        save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
        print(json.dumps({"end": arm, "success": row["success"],
                          "tokens": row["usage"]["totalTokens"],
                          "seconds": row["elapsed_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
