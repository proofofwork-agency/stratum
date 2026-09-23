"""Frozen external edit holdout: installed v10 line-edit product vs full OMP."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evals import omp_external_edit_pair as bench  # noqa: E402

BASE = ROOT / ".stratum/omp-v10-lines-holdout"
BIN = ROOT / ".stratum/guarded-wheel-venv-v10/bin/stratum"
WHEEL = ROOT / ".stratum/guarded-wheel-v10/stratum_context_runtime-0.1.0-py3-none-any.whl"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-v10-lines-holdout-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-v10-lines-holdout-results.json"
IDS = (
    "structural-swap-sibling-blocks-003",
    "structural-move-distant-block-001",
    "structural-duplicate-block-003",
    "multi-composite-multi-edit-001",
    "structural-remove-case-label-003",
    "duplicate-duplicate-line-flip-001",
    "structural-swap-sibling-blocks-008",
    "identifier-identifier-multi-edit-001",
)


def fixture(archive: tarfile.TarFile, task_id: str) -> dict:
    prefix = f"fixtures/{task_id}/"
    files = {member.name[len(prefix):]: archive.extractfile(member).read()
             for member in archive.getmembers()
             if member.name.startswith(prefix) and member.isfile()}
    inputs = {name[len("input/"):]: data for name, data in files.items()
              if name.startswith("input/")}
    expected = {name[len("expected/"):]: data for name, data in files.items()
                if name.startswith("expected/")}
    if len(inputs) != 1 or inputs.keys() != expected.keys() or "prompt.md" not in files:
        raise RuntimeError(f"Unsupported fixture: {task_id}")
    name = next(iter(inputs))
    if "/" in name or not name.endswith(".ts"):
        raise RuntimeError("Fixture must contain one plain TypeScript file")
    metadata = json.loads(files["metadata.json"])
    return {"id": task_id, "name": name, "input": inputs[name],
            "expected": expected[name], "prompt": files["prompt.md"].decode().strip(),
            "difficulty": metadata["difficulty"], "mutation": metadata.get("mutation_type")}


def workspace(task: dict, arm: str) -> tuple[Path, Path]:
    area = BASE / task["id"] / arm
    area.mkdir(parents=True, exist_ok=True)
    pointer = area / "candidate-path.txt"
    if pointer.exists():
        candidate = Path(pointer.read_text().strip())
    else:
        candidate = Path(tempfile.mkdtemp(prefix=f"stratum-v10-{arm}-"))
        pointer.write_text(str(candidate) + "\n")
    source = candidate / task["name"]
    if not source.exists():
        source.write_bytes(task["input"])
    elif source.read_bytes() != task["input"]:
        raise RuntimeError("Candidate changed before run")
    return area, candidate


def prepare() -> list[dict]:
    if not BIN.exists() or not WHEEL.exists():
        raise RuntimeError("Installed v10 wheel is missing")
    with tarfile.open(bench.ARCHIVE, "r:gz") as archive:
        tasks = [fixture(archive, task_id) for task_id in IDS]
    protocol = {
        "schema": 1, "kind": "external_omp_v10_lines_untouched_holdout",
        "model": "zai/glm-5.3-flash", "thinking": "low",
        "archive_sha256": bench.sha(bench.ARCHIVE.read_bytes()),
        "wheel_sha256": bench.sha(WHEEL.read_bytes()),
        "product_script_sha256": bench.sha((ROOT / "stratum/omp_guarded.mjs").read_bytes()),
        "product_parser_sha256": bench.sha((ROOT / "stratum/agent_coding.py").read_bytes()),
        "pair_runner_sha256": bench.sha(Path(bench.__file__).read_bytes()),
        "holdout_runner_sha256": bench.sha(Path(__file__).read_bytes()),
        "task_ids": list(IDS),
        "order": [[task["id"], arm] for i, task in enumerate(tasks)
                  for arm in (("off", "on") if i % 2 == 0 else ("on", "off"))],
        "task_manifest": [{"id": t["id"], "difficulty": t["difficulty"],
                           "mutation": t["mutation"], "source": t["name"],
                           "input_sha256": bench.sha(t["input"]),
                           "expected_sha256": bench.sha(t["expected"]),
                           "input_bytes": len(t["input"]),
                           "prompt_sha256": bench.sha(t["prompt"].encode())}
                          for t in tasks],
        "on": "Installed v10 Stratum wheel with restricted context search and line edits, parent Docker exact-file oracle",
        "off": "Full OMP 18.2.9 CLI with read/bash/edit/write",
        "grading": "Exact external fixture output bytes and no extra source files; all attempts retained.",
        "primary": "Equal quality, all-attempt logical tokens including cache reads, cost and wall time.",
        "scope": "Eight previously unused external single-file TypeScript edits: four hard and four simple; still not a global workload.",
    }
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        bench.save(PROTOCOL, protocol)
    return tasks


def main() -> None:
    tasks = prepare()
    bench.BASE = BASE
    bench.BIN = BIN
    bench.workspace = workspace
    rows = json.loads(RESULTS.read_text())["rows"] if RESULTS.exists() else []
    done = {(row["task"], row["arm"]) for row in rows}
    for i, task in enumerate(tasks):
        for arm in (("off", "on") if i % 2 == 0 else ("on", "off")):
            if (task["id"], arm) in done:
                continue
            print(json.dumps({"start": task["id"], "arm": arm}), flush=True)
            row = bench.run_off(task) if arm == "off" else bench.run_on(task)
            rows.append(row)
            bench.save(RESULTS, {"schema": 1,
                                 "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
            print(json.dumps({"end": task["id"], "arm": arm,
                              "success": row["success"],
                              "tokens": row["usage"]["totalTokens"],
                              "seconds": row["elapsed_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
