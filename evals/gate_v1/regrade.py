"""Offline re-grade of finished runs whose oracle command used the `<bundle>` placeholder.

Some mined task bundles wrote `oracle_cmd` as `cp -R <bundle>/oracle/. . && <test>`. Runner
versions before the fix did not substitute `<bundle>`, so /bin/sh parsed `<bundle` as an input
redirect ("bundle: No such file or directory") and every such run was graded as a failure.

This script re-grades a finished run from its saved agent.patch with `<bundle>` substituted
(shell-quoted). It uses the runner's own grade_patch in a fresh isolated copy. No model calls.
The original result.json is NEVER modified. The outcome is written to regrade.json next to it,
with the reason and both verdicts.

Usage: python -m evals.gate_v1.regrade <run_dir> [<run_dir> ...]
"""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

from . import runner as R


def regrade(run_dir: Path) -> dict:
    result = json.loads((run_dir / "result.json").read_text())
    cfg = json.loads((run_dir / "run-config.json").read_text())
    bundle = Path(cfg["task"])
    if "/sealed/" in str(bundle) and not (run_dir / "ALLOW_SEALED_REGRADE").exists():
        raise SystemExit(f"Refusing to re-grade a sealed-task run without an explicit marker: {run_dir}")
    task = R.validate_bundle(bundle)
    if "<bundle>" not in str(task.get("oracle_cmd", "")):
        return {"run": run_dir.name, "skipped": "oracle_cmd has no <bundle> placeholder"}
    fixed = dict(task)
    fixed["oracle_cmd"] = str(task["oracle_cmd"]).replace("<bundle>", shlex.quote(str(bundle)))
    prepared = R.BENCH / "prepared" / task["id"]
    patch = run_dir / "agent.patch"
    out_dir = run_dir / "regrade"
    if out_dir.exists():
        R.force_rmtree(out_dir)
    out_dir.mkdir()
    grade = R.grade_patch(fixed, bundle, prepared, patch, out_dir, 600)
    record = {
        "run": run_dir.name,
        "reason": "oracle_cmd contained an unsubstituted <bundle> placeholder; original grade was an infra artefact",
        "original": {k: result["grade"].get(k) for k in ("passed", "failure_class", "oracle_exit")},
        "regrade": {k: grade.get(k) for k in ("passed", "failure_class", "oracle_exit", "seconds")},
        "stop_reason": result.get("stop_reason"),
        "model_error": result.get("model_error"),
    }
    # A run that stopped on a cap or infra error stays failed regardless of the oracle.
    if result.get("stop_reason") or result.get("model_error"):
        record["regrade"]["passed"] = False
        record["regrade"]["note"] = "run stopped on cap/infra error; oracle outcome not counted"
    (run_dir / "regrade.json").write_text(json.dumps(record, indent=1))
    return record


def main(argv: list[str]) -> int:
    for p in argv:
        print(json.dumps(regrade(Path(p).resolve())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
