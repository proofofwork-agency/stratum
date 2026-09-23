"""Paired experiment for moving the dynamic writable scope to the end of the system prompt."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import time

from evals import omp_external_edit_pair as bench
from evals.omp_v10_lines_holdout import fixture

ROOT = Path(__file__).resolve().parents[1]
AREA = ROOT / ".stratum/omp-v18-stable-prefix-pair"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-v18-stable-prefix-pair-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-v18-stable-prefix-pair-results.json"
IDS = ("literal-flip-boolean-001", "structural-duplicate-block-006",
       "structural-move-distant-block-010", "call-swap-call-args-001")
SCRIPTS = {"v16": ROOT / "stratum/omp_guarded.mjs",
           "v18": ROOT / "evals/omp_guarded_v18_stable_prefix.mjs"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def main() -> None:
    if RESULTS.exists():
        raise RuntimeError("Frozen pair already started")
    with tarfile.open(bench.ARCHIVE, "r:gz") as archive:
        tasks = [fixture(archive, task_id) for task_id in IDS]
    protocol = {"schema": 1, "kind": "stable_prefix_paired_experiment",
                "model": "zai/glm-5.3-flash", "thinking": "low",
                "archive_sha256": sha(bench.ARCHIVE.read_bytes()),
                "task_manifest": [{"id": t["id"], "source": t["name"],
                                   "input_sha256": sha(t["input"]), "expected_sha256": sha(t["expected"]),
                                   "input_bytes": len(t["input"]), "prompt_sha256": sha(t["prompt"].encode())}
                                  for t in tasks],
                "scripts_sha256": {arm: sha(script.read_bytes()) for arm, script in SCRIPTS.items()},
                "order": [[tasks[0]["id"], "v16"], [tasks[0]["id"], "v18"],
                          [tasks[1]["id"], "v18"], [tasks[1]["id"], "v16"],
                          [tasks[2]["id"], "v16"], [tasks[2]["id"], "v18"],
                          [tasks[3]["id"], "v18"], [tasks[3]["id"], "v16"]],
                "grading": "Exact expected bytes for each independent fixture, no extra files, all attempts retained.",
                "scope": "Four previously unused TypeScript edit fixtures of varied edit type and source size; development comparison, not global workload."}
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        save(PROTOCOL, protocol)
    task_map = {task["id"]: task for task in tasks}
    rows = []
    for task_id, arm in protocol["order"]:
        task = task_map[task_id]
        candidate = AREA / task_id / arm
        candidate.mkdir(parents=True, exist_ok=True)
        (candidate / task["name"]).write_bytes(task["input"])
        request = {"model": protocol["model"], "prompt": task["prompt"],
                   "cwd": str(candidate.resolve()), "writable": [task["name"]]}
        print(json.dumps({"start": task_id, "arm": arm}), flush=True)
        started = time.monotonic()
        run = subprocess.run(["bun", str(SCRIPTS[arm])], cwd=ROOT, input=json.dumps(request),
                             capture_output=True, text=True, timeout=180)
        elapsed = round(time.monotonic() - started, 3)
        area = AREA / task_id
        (area / f"{arm}-events.jsonl").write_text(run.stdout)
        (area / f"{arm}-stderr.log").write_text(run.stderr)
        usage, tools, valid = bench.parse_events(run.stdout)
        actual = (candidate / task["name"]).read_bytes()
        row = {"task": task_id, "arm": arm, "exit_code": run.returncode,
               "model_valid": valid, "passed": run.returncode == 0 and valid and actual == task["expected"]
               and sorted(p.relative_to(candidate).as_posix() for p in candidate.rglob("*") if p.is_file()) == [task["name"]],
               "actual_sha256": sha(actual), "expected_sha256": sha(task["expected"]),
               "usage": usage, "tool_calls": tools, "seconds": elapsed}
        rows.append(row)
        save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
        print(json.dumps({"end": task_id, "arm": arm, "passed": row["passed"],
                          "tokens": usage["totalTokens"], "seconds": elapsed}), flush=True)


if __name__ == "__main__":
    main()
