"""Untouched external OMP edit fixtures for v6 bounded batched edits."""
from __future__ import annotations

import json
from pathlib import Path
import tarfile

from evals import omp_external_edit_pair as bench

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / ".stratum/omp-external-edit-v6-holdout"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-external-edit-v6-holdout-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-external-edit-v6-holdout-results.json"
WHEEL = ROOT / ".stratum/guarded-wheel-v6/stratum_context_runtime-0.1.0-py3-none-any.whl"
IDS = (
    "identifier-identifier-multi-edit-007",
    "duplicate-duplicate-line-flip-003",
    "structural-swap-adjacent-lines-004",
    "structural-swap-sibling-blocks-012",
    "structural-duplicate-block-004",
    "structural-remove-case-label-007",
    "multi-composite-multi-edit-004",
    "multi-composite-multi-edit-012",
)


def prepare() -> list[dict]:
    with tarfile.open(bench.ARCHIVE, "r:gz") as archive:
        tasks = [bench.fixture(archive, task_id) for task_id in IDS]
    protocol = {
        "schema": 1, "kind": "external_omp_edit_v6_untouched_holdout",
        "model": "zai/glm-5.3-flash", "thinking": "low",
        "archive_sha256": bench.sha(bench.ARCHIVE.read_bytes()),
        "wheel_sha256": bench.sha(WHEEL.read_bytes()),
        "product_script_sha256": bench.sha((ROOT / "stratum/omp_guarded.mjs").read_bytes()),
        "pair_runner_sha256": bench.sha(Path(bench.__file__).read_bytes()),
        "holdout_runner_sha256": bench.sha(Path(__file__).read_bytes()),
        "task_ids": list(IDS),
        "order": [[task["id"], arm] for i, task in enumerate(tasks)
                  for arm in (("off", "on") if i % 2 == 0 else ("on", "off"))],
        "task_manifest": [
            {"id": t["id"], "difficulty": t["difficulty"], "mutation": t["mutation"],
             "source": t["name"], "input_sha256": bench.sha(t["input"]),
             "expected_sha256": bench.sha(t["expected"]), "input_bytes": len(t["input"]),
             "input_lines": t["input"].count(b"\n"), "prompt_sha256": bench.sha(t["prompt"].encode())}
            for t in tasks
        ],
        "on": "Installed v6 Stratum wheel guarded OMP SDK agent; parent Docker exact-file oracle",
        "off": "Full OMP 18.2.9 CLI, read/bash/edit/write; identical model and fixture prompt",
        "grading": "Exact expected output bytes and no extra source files; all attempts retained.",
        "primary": "Quality parity and all-attempt logical tokens including cache reads. Input, output, cache, cost and wall time separately.",
        "scope": "Eight previously unused external single-file edit precision tasks, not representative persistent multi-repo sessions.",
    }
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen holdout protocol differs")
    else:
        bench.save(PROTOCOL, protocol)
    return tasks


def main() -> None:
    tasks = prepare()
    bench.BASE = BASE
    rows = json.loads(RESULTS.read_text())["rows"] if RESULTS.exists() else []
    done = {(row["task"], row["arm"]) for row in rows}
    for i, task in enumerate(tasks):
        for arm in (("off", "on") if i % 2 == 0 else ("on", "off")):
            if (task["id"], arm) in done:
                continue
            print(json.dumps({"start": task["id"], "arm": arm}), flush=True)
            result = bench.run_off(task) if arm == "off" else bench.run_on(task)
            rows.append(result)
            bench.save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
            print(json.dumps({"end": task["id"], "arm": arm, "success": result["success"],
                              "tokens": result["usage"]["totalTokens"],
                              "seconds": result["elapsed_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
