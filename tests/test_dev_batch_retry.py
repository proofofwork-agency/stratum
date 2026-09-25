"""Protocol §9 in the batch driver: one retry after an infrastructure failure, never after a cap
hit or a broken patch, in the same order position; a double failure is reported infra-incomplete."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_path = os.environ.get("DEV_BATCH_PATH")
if _path:
    _spec = importlib.util.spec_from_file_location("dev_batch_under_test", _path)
    B = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(B)
else:
    from evals.gate_v1 import dev_batch as B


@pytest.fixture()
def bench(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "BENCH", tmp_path / "bench")
    monkeypatch.setattr(B, "STRATUM", tmp_path)
    monkeypatch.setattr(B, "boot_time", lambda: 123)
    (tmp_path / "bench" / "runs").mkdir(parents=True)
    arm = tmp_path / "arm.json"
    arm.write_text(json.dumps({"name": "stratum", "variant": "v2"}))
    task = tmp_path / "tasks" / "t1"
    task.mkdir(parents=True)
    started: list[str] = []

    def run(outcomes: list, retries: int = 1) -> int:
        """outcomes: per started run, a failure class (None = pass) or "died" (no result.json, rc 1)."""
        queue = list(outcomes)

        def fake(cmd, **_):
            run_id = cmd[cmd.index("--run-id") + 1]
            started.append(run_id)
            rd = tmp_path / "bench" / "runs" / run_id
            rd.mkdir()
            outcome = queue.pop(0)
            if outcome == "died":
                return subprocess.CompletedProcess(cmd, 1, "", "Traceback: boom")
            (rd / "result.json").write_text(json.dumps({"passed": outcome is None, "grade": {"failure_class": outcome}}))
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"run_id": run_id}), "")

        monkeypatch.setattr(B.subprocess, "run", fake)
        monkeypatch.setattr(sys, "argv", ["dev_batch", "--manifest", "m.json", "--batch-id", "b", "--repeats", "1",
                                          "--task", str(task), "--arm", str(arm), "--infra-retries", str(retries)])
        return B.main()

    return {"run": run, "started": started, "runs": tmp_path / "bench" / "runs"}


def test_infra_failure_is_retried_once(bench):
    assert bench["run"](["infra_error", None]) == 0
    assert bench["started"] == ["b-t1-v2-r0", "b-t1-v2-r0-retry1"]


def test_runner_death_is_retried(bench):
    rc = bench["run"](["died", None])
    assert bench["started"] == ["b-t1-v2-r0", "b-t1-v2-r0-retry1"]
    assert rc == 1  # the dead attempt is still reported as a failure


def test_double_infra_failure_is_infra_incomplete(bench, capsys):
    assert bench["run"](["infra_error", "infra_error"]) == 1
    assert bench["started"] == ["b-t1-v2-r0", "b-t1-v2-r0-retry1"]
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["infra_incomplete"] == ["b-t1-v2-r0"]


@pytest.mark.parametrize("failure", ["timeout", "test_fail", "patch_apply_fail", None])
def test_normal_outcomes_are_never_retried(bench, failure):
    assert bench["run"]([failure]) == 0
    assert bench["started"] == ["b-t1-v2-r0"]


def test_without_retries_behaviour_is_unchanged(bench):
    assert bench["run"](["infra_error"], retries=0) == 0
    assert bench["started"] == ["b-t1-v2-r0"]


def test_resume_runs_only_the_missing_retry(bench):
    rd = bench["runs"] / "b-t1-v2-r0"
    rd.mkdir()
    (rd / "result.json").write_text(json.dumps({"passed": False, "grade": {"failure_class": "infra_error"}}))
    assert bench["run"]([None]) == 0
    assert bench["started"] == ["b-t1-v2-r0-retry1"]


def test_resume_skips_a_completed_valid_run(bench):
    rd = bench["runs"] / "b-t1-v2-r0"
    rd.mkdir()
    (rd / "result.json").write_text(json.dumps({"passed": False, "grade": {"failure_class": "test_fail"}}))
    assert bench["run"]([]) == 0
    assert bench["started"] == []


def test_clock_guard_uses_injected_clocks():
    first = B.sample_clock(lambda: 1000.0, lambda: 10.0, lambda: 123)
    normal = B.sample_clock(lambda: 1010.0, lambda: 20.0, lambda: 123)
    sleep = B.sample_clock(lambda: 1200.0, lambda: 20.0, lambda: 123)
    reboot = B.sample_clock(lambda: 1010.0, lambda: 20.0, lambda: 124)
    backwards = B.sample_clock(lambda: 800.0, lambda: 20.0, lambda: 123)
    assert B.interruption_reason(first, normal, 120) is None
    assert "slept" in B.interruption_reason(first, sleep, 120)
    assert "rebooted" in B.interruption_reason(first, reboot, 120)
    assert "drift -210.0s" in B.interruption_reason(first, backwards, 120)  # a clock stepped back is caught too
    at_limit = B.sample_clock(lambda: 1130.0, lambda: 20.0, lambda: 123)
    assert B.interruption_reason(first, at_limit, 120) is None  # drift exactly at the threshold passes


def test_sleep_marks_result_infrastructure_and_retries_in_order(bench, monkeypatch, capsys):
    samples = iter([{"wall_seconds": 1000.0, "monotonic_seconds": 10.0, "boot_epoch_seconds": 123},
                    {"wall_seconds": 1200.0, "monotonic_seconds": 20.0, "boot_epoch_seconds": 123},
                    {"wall_seconds": 1210.0, "monotonic_seconds": 30.0, "boot_epoch_seconds": 123},
                    {"wall_seconds": 1220.0, "monotonic_seconds": 40.0, "boot_epoch_seconds": 123}])
    monkeypatch.setattr(B, "sample_clock", lambda: next(samples))
    assert bench["run"]([None, None]) == 0
    assert bench["started"] == ["b-t1-v2-r0", "b-t1-v2-r0-retry1"]
    rd = bench["runs"] / "b-t1-v2-r0"
    assert (rd / "batch-clock.json").exists() and (rd / "batch-interruption.json").exists()
    result = json.loads((rd / "result.json").read_text())
    assert result["grade"]["failure_class"] == "infra_error" and result["passed"] is False
    assert result["batch_interruption"]["original_passed"] is True
    assert B.infra_failure(rd) is True
    assert B.infra_failure(bench["runs"] / "b-t1-v2-r0-retry1") is False
    lines = capsys.readouterr().out.splitlines()
    assert "=== start b-t1-v2-r0" in lines
    assert any(line.startswith("=== end b-t1-v2-r0 rc=0 {\"run_id\":") for line in lines)


def test_double_sleep_drops_pair_after_one_retry(bench, monkeypatch, capsys):
    samples = iter([{"wall_seconds": 1000.0, "monotonic_seconds": 10.0, "boot_epoch_seconds": 123},
                    {"wall_seconds": 1200.0, "monotonic_seconds": 20.0, "boot_epoch_seconds": 123},
                    {"wall_seconds": 1210.0, "monotonic_seconds": 30.0, "boot_epoch_seconds": 123},
                    {"wall_seconds": 1410.0, "monotonic_seconds": 40.0, "boot_epoch_seconds": 123}])
    monkeypatch.setattr(B, "sample_clock", lambda: next(samples))
    assert bench["run"]([None, None]) == 1
    assert bench["started"] == ["b-t1-v2-r0", "b-t1-v2-r0-retry1"]
    assert B.infra_failure(bench["runs"] / "b-t1-v2-r0-retry1") is True
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["infra_incomplete"] == ["b-t1-v2-r0"]
