"""Screen 3 oracle receipts remain after disposable grade workspaces are removed."""

import json
import sys

from evals.gate_v1.runner import ORACLE_OUTPUT_LIMIT, grade_patch, oracle_inventory, retain_oracle_output, sha


def test_large_output_keeps_head_tail_and_inventory(tmp_path):
    rd = tmp_path / "run" / "grade-issue-00"
    out = b"HEAD" + b"x" * (ORACLE_OUTPUT_LIMIT + 100) + b"TAIL"
    receipt = retain_oracle_output(rd, "echo test", out, b"error", 1, 2.5)
    kept = (rd / "oracle.stdout").read_bytes()
    assert kept.startswith(b"HEAD") and kept.endswith(b"TAIL")
    assert len(kept) + (rd / "oracle.stderr").stat().st_size <= ORACLE_OUTPUT_LIMIT
    assert receipt["oracle_output"]["stdout"]["truncated"] is True
    assert json.loads((rd / "oracle.meta.json").read_text())["command"] == "echo test"
    inventory = oracle_inventory(tmp_path / "run")
    assert {x["path"] for x in inventory} == {f"grade-issue-00/oracle.{name}" for name in ("stdout", "stderr", "meta.json")}
    assert all(x["sha256"] == sha(tmp_path / "run" / x["path"]) for x in inventory)


def test_snapshot_and_final_oracle_receipts_survive_grade_cleanup(tmp_path):
    prepared = tmp_path / "prepared"
    prepared.mkdir()
    (prepared / "file.txt").write_text("base")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    patch = tmp_path / "empty.patch"
    patch.write_text("")
    task = {"oracle_cmd": [sys.executable, "-c", "import sys; print('visible'); print('failure', file=sys.stderr); sys.exit(1)"]}
    run = tmp_path / "run"
    snapshot = grade_patch(task, bundle, prepared, patch, run / "grade-issue-00", 5)
    final = grade_patch(task, bundle, prepared, patch, run / "grade-issue-00" / "final", 5)
    assert snapshot["oracle_exit"] == final["oracle_exit"] == 1
    assert snapshot["oracle_command"] == task["oracle_cmd"]
    assert (run / "grade-issue-00" / "oracle.stdout").read_bytes() == b"visible\n"
    assert (run / "grade-issue-00" / "final" / "oracle.stderr").read_bytes() == b"failure\n"
    assert not (run / "grade-issue-00" / "grade").exists()
    assert not (run / "grade-issue-00" / "final" / "grade").exists()
    assert len(oracle_inventory(run)) == 6
