"""Sequence grading (protocol §9): a crash grading any final patch makes the run infrastructure, even
after an earlier normal failure; snapshot crashes and unreached issues never do."""

from evals.gate_v1.runner import sequence_failure_class


def issue(final, snapshot=None):
    ok = lambda c: {"passed": c is None, "failure_class": c}  # noqa: E731
    return {"task_id": "i", "snapshot": ok(snapshot), "final": ok(final)}


def test_all_finals_pass():
    assert sequence_failure_class([issue(None), issue(None)]) is None


def test_a_final_grading_crash_is_not_masked_by_an_earlier_failure():
    assert sequence_failure_class([issue("test_fail"), issue("infra_error")]) == "infra_error"


def test_first_normal_failure_otherwise():
    assert sequence_failure_class([issue(None), issue("patch_apply_fail"), issue("test_fail")]) == "patch_apply_fail"


def test_snapshot_crashes_and_unreached_issues_are_not_infrastructure():
    assert sequence_failure_class([issue(None, snapshot="infra_error"), issue(None, snapshot="not_reached")]) is None


def test_a_failed_final_without_a_class_still_fails():
    assert sequence_failure_class([{"task_id": "i", "snapshot": {}, "final": {"passed": False}}]) == "test_fail"
