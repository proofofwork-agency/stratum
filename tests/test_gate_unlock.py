"""Sealed-bundle unlock guard (screen protocol §8): sealed inputs stay closed unless a
complete, still-valid unlock record binds the protocol, the DEV treatment manifest and every
non-task file that manifest hashes (including the runner itself)."""

import json
from pathlib import Path

import pytest

from evals.gate_v1 import runner as R


@pytest.fixture()
def setup(tmp_path, monkeypatch):
    monkeypatch.delenv(R.UNLOCK_ENV, raising=False)
    sealed = tmp_path / "sealed" / "fake"
    sealed.mkdir(parents=True)
    (sealed / "task.json").write_text(json.dumps({"id": "fake"}))
    protocol = tmp_path / "protocol.md"
    protocol.write_text("protocol v1\n")
    runner_py = str(Path(R.__file__).resolve())
    manifest = tmp_path / "dev.json"
    manifest.write_text(json.dumps({"tasks": [], "hashes": {runner_py: R.sha(Path(runner_py))}}))
    record = tmp_path / "unlock.json"

    def write(bound=None, **extra):
        bound = bound if bound is not None else {
            str(protocol): R.sha(protocol), str(manifest): R.sha(manifest), runner_py: R.sha(Path(runner_py))}
        record.write_text(json.dumps({"protocol": str(protocol), "manifest": str(manifest), "bound": bound, **extra}))
        monkeypatch.setenv(R.UNLOCK_ENV, str(record))

    return {"sealed": sealed, "protocol": protocol, "manifest": manifest, "runner": runner_py, "write": write}


def test_closed_without_record(setup):
    with pytest.raises(ValueError):
        R.validate_bundle(setup["sealed"])


def test_opens_with_complete_record(setup):
    setup["write"]()
    assert R.validate_bundle(setup["sealed"])["id"] == "fake"


def test_partial_record_stays_closed(setup):
    # Binding only the runner (no protocol or manifest) must not unlock.
    setup["write"](bound={setup["runner"]: R.sha(Path(setup["runner"]))})
    with pytest.raises(ValueError):
        R.validate_bundle(setup["sealed"])


def test_record_missing_treatment_file_stays_closed(setup):
    p, m = setup["protocol"], setup["manifest"]
    setup["write"](bound={str(p): R.sha(p), str(m): R.sha(m)})
    with pytest.raises(ValueError):
        R.validate_bundle(setup["sealed"])


def test_changed_protocol_closes_again(setup):
    setup["write"]()
    setup["protocol"].write_text("protocol v1 EDITED\n")
    with pytest.raises(ValueError):
        R.validate_bundle(setup["sealed"])


def test_sealed_inputs_are_not_hashed_without_unlock(setup, tmp_path):
    price = tmp_path / "price.json"
    price.write_text("{}")
    with pytest.raises(ValueError):
        R.required_hashes([], [setup["sealed"]], price)


def test_batch_driver_and_analysis_are_frozen_with_the_runner(tmp_path):
    price = tmp_path / "price.json"
    price.write_text("{}")
    hashed = set(R.required_hashes([], [], price))
    for name in ("runner.py", "metrics.py", "dev_batch.py", "screen_report.py", "screen2_report.py", "screen3_report.py"):
        assert str(Path(R.__file__).with_name(name).resolve()) in hashed
