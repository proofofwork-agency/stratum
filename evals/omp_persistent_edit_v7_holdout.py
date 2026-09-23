"""Fresh five-turn persistent coding session for v7 initial source evidence."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "oh-my-pi/python/omp-rpc/src"))
from omp_rpc import RpcClient  # noqa: E402
from evals import omp_persistent_edit_session as session  # noqa: E402

BASE = ROOT / ".stratum/omp-persistent-edit-v7-holdout"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-persistent-edit-v7-holdout-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-persistent-edit-v7-holdout-results.json"
WHEEL = ROOT / ".stratum/guarded-wheel-v7/stratum_context_runtime-0.1.0-py3-none-any.whl"
IDS = (
    "structural-swap-if-else-008",
    "structural-move-distant-block-004",
    "structural-move-distant-block-003",
    "structural-wrap-redundant-if-014",
    "multi-composite-multi-edit-002",
)


def fixture(archive: tarfile.TarFile, task_id: str) -> dict:
    prefix = f"fixtures/{task_id}/"
    files = {member.name[len(prefix):]: archive.extractfile(member).read()
             for member in archive.getmembers() if member.name.startswith(prefix) and member.isfile()}
    inputs = {key[len("input/"):]: value for key, value in files.items() if key.startswith("input/")}
    expected = {key[len("expected/"):]: value for key, value in files.items() if key.startswith("expected/")}
    if len(inputs) != 1 or inputs.keys() != expected.keys():
        raise RuntimeError("Unsupported external task")
    name = next(iter(inputs))
    meta = json.loads(files["metadata.json"])
    if "/" in name or not name.endswith(".ts") or meta.get("difficulty") not in {"medium", "hard"}:
        raise RuntimeError("Unexpected fixture type")
    return {"id": task_id, "name": name, "prompt": files["prompt.md"].decode().strip(),
            "input": inputs[name], "expected": expected[name],
            "difficulty": meta["difficulty"], "mutation": meta.get("mutation_type")}


def prepare() -> list[dict]:
    with tarfile.open(session.bench.ARCHIVE, "r:gz") as archive:
        tasks = [fixture(archive, task_id) for task_id in IDS]
    if len({t["name"] for t in tasks}) != len(tasks):
        raise RuntimeError("Session task files must be distinct")
    protocol = {
        "schema": 1, "kind": "fresh_five_turn_external_persistent_coding_holdout",
        "model": "zai/glm-5.3-flash", "thinking": "low",
        "archive_sha256": session.bench.sha(session.bench.ARCHIVE.read_bytes()),
        "wheel_sha256": session.bench.sha(WHEEL.read_bytes()),
        "product_script_sha256": session.bench.sha((ROOT / "stratum/omp_guarded.mjs").read_bytes()),
        "session_runner_sha256": session.bench.sha(Path(session.__file__).read_bytes()),
        "holdout_runner_sha256": session.bench.sha(Path(__file__).read_bytes()),
        "task_ids": list(IDS),
        "task_manifest": [{"id": t["id"], "source": t["name"], "difficulty": t["difficulty"],
                           "input_sha256": session.bench.sha(t["input"]),
                           "expected_sha256": session.bench.sha(t["expected"]),
                           "input_bytes": len(t["input"]), "prompt_sha256": session.bench.sha(t["prompt"].encode())}
                          for t in tasks],
        "off": "One persistent OMP RPC process with read/bash/edit/write across five user turns; no session save.",
        "on": "Five installed Stratum v7 code runs on one evolving repo, fresh bounded context each turn, Docker exact-file oracle, explicit promotion.",
        "grading": "Each turn exact expected target bytes, all other tracked files unchanged; all attempts retained.",
        "meter": "All assistant message_end usage including cache reads; input/output/cache/cost/turns/time separately.",
        "scope": "Five previously unused external edits on distinct files in one repo. Two hard, three medium; not complex multi-file repair.",
    }
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen v7 session protocol differs")
    else:
        session.save(PROTOCOL, protocol)
    for arm in ("off", "on"):
        repo = BASE / arm / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        for task in tasks:
            path = repo / task["name"]
            if not path.exists():
                path.write_bytes(task["input"])
            elif not RESULTS.exists() and path.read_bytes() != task["input"]:
                raise RuntimeError("Session repo changed before first turn")
    return tasks


def main() -> None:
    tasks = prepare()
    if RESULTS.exists():
        raise RuntimeError("Persistent holdout cannot be resumed safely; previous receipts retained")
    session.BASE = BASE
    rows = []
    with RpcClient(model="zai/glm-5.3-flash", thinking="low", no_session=True,
                   no_skills=True, no_rules=True, no_title=True,
                   tools=("read", "bash", "edit", "write"),
                   extra_args=("--no-extensions", "--system-prompt", session.SYSTEM,
                               "--approval-mode", "yolo"),
                   cwd=BASE / "off" / "repo", request_timeout=190) as client:
        for i, task in enumerate(tasks):
            for arm in (("off", "on") if i % 2 == 0 else ("on", "off")):
                print(json.dumps({"start": i + 1, "task": task["id"], "arm": arm}), flush=True)
                row = session.run_off(client, tasks, i) if arm == "off" else session.run_on(tasks, i)
                rows.append(row)
                session.save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
                print(json.dumps({"end": i + 1, "arm": arm, "success": row["success"],
                                  "target_passed": row["grade"]["target_passed"],
                                  "tokens": row["usage"]["totalTokens"],
                                  "seconds": row["elapsed_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
