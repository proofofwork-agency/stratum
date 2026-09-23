"""Development-only direct SDK probe for context-bearing source_search."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evals import omp_external_edit_pair as bench  # noqa: E402

SCRIPT = ROOT / "evals/omp_guarded_v8_search_context.mjs"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-v8-search-context-development.json"
IDS = (
    "structural-swap-adjacent-lines-004",
    "structural-remove-case-label-007",
    "multi-composite-multi-edit-004",
    "multi-composite-multi-edit-012",
)


def main() -> None:
    if RESULTS.exists():
        raise RuntimeError("Development result already exists")
    with tarfile.open(bench.ARCHIVE, "r:gz") as archive:
        tasks = [bench.fixture(archive, task_id) for task_id in IDS]
    rows = []
    for task in tasks:
        with tempfile.TemporaryDirectory(prefix="stratum-v8-dev-") as folder:
            candidate = Path(folder)
            source = candidate / task["name"]
            source.write_bytes(task["input"])
            request = {"model": "zai/glm-5.3-flash", "prompt": task["prompt"],
                       "cwd": str(candidate), "writable": [task["name"]]}
            start = time.monotonic()
            run = subprocess.run(["bun", str(SCRIPT)], cwd=ROOT,
                                 input=json.dumps(request), text=True,
                                 capture_output=True, timeout=170)
            elapsed = round(time.monotonic() - start, 3)
            usage, tools, valid = bench.parse_events(run.stdout)
            row = {"id": task["id"], "passed": run.returncode == 0 and valid and
                   source.read_bytes() == task["expected"] and
                   {p.name for p in candidate.iterdir()} == {task["name"]},
                   "model_valid": valid, "exit_code": run.returncode,
                   "usage": usage, "tools": tools, "seconds": elapsed,
                   "source_hash": hashlib.sha256(source.read_bytes()).hexdigest(),
                   "expected_hash": hashlib.sha256(task["expected"]).hexdigest()}
            rows.append(row)
            bench.save(RESULTS, {"schema": 1, "kind": "v8_search_context_development",
                                "script_hash": hashlib.sha256(SCRIPT.read_bytes()).hexdigest(),
                                "archive_hash": hashlib.sha256(bench.ARCHIVE.read_bytes()).hexdigest(),
                                "runner_hash": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                                "ids": list(IDS), "rows": rows,
                                "scope": "Reuses four v6 holdout tasks for development; not independent validation."})
            print(json.dumps({"id": task["id"], "passed": row["passed"],
                              "tokens": usage["totalTokens"], "seconds": elapsed,
                              "tools": tools}), flush=True)
            (ROOT / ".stratum" / f"v8-dev-{task['id']}.jsonl").write_text(run.stdout)
            if run.stderr:
                (ROOT / ".stratum" / f"v8-dev-{task['id']}.stderr").write_text(run.stderr)


if __name__ == "__main__":
    main()
