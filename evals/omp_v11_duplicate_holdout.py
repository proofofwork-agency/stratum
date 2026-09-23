"""External-source injected duplicate repair: installed v11 versus OMP."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evals import omp_external_edit_pair as bench  # noqa: E402

BASE = ROOT / ".stratum/omp-v11-duplicate-holdout"
BIN = ROOT / ".stratum/guarded-wheel-venv-v11/bin/stratum"
WHEEL = ROOT / ".stratum/guarded-wheel-v11/stratum_context_runtime-0.1.0-py3-none-any.whl"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-v11-duplicate-holdout-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-v11-duplicate-holdout-results.json"
SOURCE = ROOT.parent / "oh-my-pi/packages/collab-web/src/lib"
CASES = (
    ("theme-duplicate", "theme.ts", 36, 39, 'if (typeof document !== "undefined") {'),
    ("format-duplicate", "format.ts", 76, 90, "if (Array.isArray(m)) {"),
    ("client-duplicate", "client.ts", 145, 149, 'if (this.#phase === "ended") {'),
)


def tasks() -> list[dict]:
    result = []
    for task_id, name, first, last, literal in CASES:
        original = (SOURCE / name).read_bytes()
        lines = original.decode("utf-8").split("\n")
        block = lines[first - 1:last]
        if not block or literal not in block[0] or len(block) < 3:
            raise RuntimeError("Fixture source moved")
        mutated = "\n".join(lines[:last] + [""] + block + lines[last:]).encode()
        prompt = (f"In {name}, the block starting with `{literal}` appears twice in a row. "
                  "The second copy is a copy-paste mistake. Delete the second copy, "
                  "keep the first, and change nothing else.")
        result.append({"id": task_id, "name": name, "input": mutated,
                       "expected": original, "prompt": prompt,
                       "difficulty": "injected", "mutation": "adjacent_duplicate_block"})
    return result


def workspace(task: dict, arm: str) -> tuple[Path, Path]:
    area = BASE / task["id"] / arm
    area.mkdir(parents=True, exist_ok=True)
    pointer = area / "candidate-path.txt"
    if pointer.exists():
        candidate = Path(pointer.read_text().strip())
    else:
        candidate = Path(tempfile.mkdtemp(prefix=f"stratum-v11-{arm}-"))
        pointer.write_text(str(candidate) + "\n")
    source = candidate / task["name"]
    if not source.exists():
        source.write_bytes(task["input"])
    elif source.read_bytes() != task["input"]:
        raise RuntimeError("Candidate changed before run")
    return area, candidate


def prepare() -> list[dict]:
    if not WHEEL.exists() or not BIN.exists():
        raise RuntimeError("Installed v11 wheel missing")
    cases = tasks()
    protocol = {
        "schema": 1, "kind": "omp_external_source_duplicate_repair",
        "model": "zai/glm-5.3-flash", "thinking": "low",
        "wheel_sha256": bench.sha(WHEEL.read_bytes()),
        "product_script_sha256": bench.sha((ROOT / "stratum/omp_guarded.mjs").read_bytes()),
        "helper_sha256": bench.sha((ROOT / "stratum/omp_duplicate_op.mjs").read_bytes()),
        "parser_sha256": bench.sha((ROOT / "stratum/agent_coding.py").read_bytes()),
        "pair_runner_sha256": bench.sha(Path(bench.__file__).read_bytes()),
        "holdout_runner_sha256": bench.sha(Path(__file__).read_bytes()),
        "order": [[task["id"], arm] for i, task in enumerate(cases)
                  for arm in (("off", "on") if i % 2 == 0 else ("on", "off"))],
        "task_manifest": [{"id": t["id"], "source": t["name"],
                           "source_sha256": bench.sha(t["expected"]),
                           "input_sha256": bench.sha(t["input"]),
                           "prompt_sha256": bench.sha(t["prompt"].encode())}
                          for t in cases],
        "off": "Full OMP 18.2.9 read/bash/edit/write",
        "on": "Installed v11 wheel, guarded source_remove_duplicate, parent Docker exact-file oracle",
        "grading": "Exact original external source bytes and no extra candidate files; all attempts counted.",
        "scope": "Three new injected duplicate-block repairs in external OMP TypeScript sources; focused operation holdout, not global workload.",
    }
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        bench.save(PROTOCOL, protocol)
    return cases


def main() -> None:
    cases = prepare()
    bench.BASE = BASE
    bench.BIN = BIN
    bench.workspace = workspace
    rows = json.loads(RESULTS.read_text())["rows"] if RESULTS.exists() else []
    done = {(row["task"], row["arm"]) for row in rows}
    for i, task in enumerate(cases):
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
