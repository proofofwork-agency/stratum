"""Screen report (protocol §5 and §9): cap hits are failures, never infrastructure; one retry after
an infrastructure failure; a double failure drops the pair for all arms; deviations and missing
planned cells are disclosed; outcome classes follow the pre-registered gates."""

import json

import pytest

from evals.gate_v1 import screen_report as S


@pytest.fixture()
def bench(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "BENCH", tmp_path)
    (tmp_path / "runs").mkdir()
    (tmp_path / "batches").mkdir()

    def mk(run_id, variant, unit="t1", tokens=100, passed=True, failure=None, cost=1.0, wall=10.0,
           stop_reason=None, model_error=None, result=True, regrade=None):
        rd = tmp_path / "runs" / run_id
        rd.mkdir()
        (rd / "run-config.json").write_text(json.dumps({"task": f"/x/tasks/{unit}", "variant": variant, "sequence": None}))
        if result:
            (rd / "result.json").write_text(json.dumps({
                "variant": variant, "passed": passed, "grade": {"failure_class": failure},
                "stop_reason": stop_reason, "model_error": model_error,
                "metrics": {"total_tokens": tokens, "recomputed_cost_usd": cost, "wall_seconds": wall}}))
        if regrade is not None:
            (rd / "regrade.json").write_text(json.dumps({"regrade": regrade}))

    def report(*prefixes, dev=False):
        out = tmp_path / "report.json"
        S.main([*prefixes, "--json", str(out), *(["--dev"] if dev else [])])
        return json.loads(out.read_text())

    def plan(batch, entries):
        arms = {}
        for variant in {v for _, _, v in entries}:
            arms[variant] = tmp_path / f"{variant}.json"
            arms[variant].write_text(json.dumps({"name": variant, "variant": variant}))
        (tmp_path / "batches" / f"{batch}-plan.json").write_text(json.dumps(
            [{"repeat": r, "task": f"/x/tasks/{u}", "arm": str(arms[v])} for r, u, v in entries]))

    return {"mk": mk, "report": report, "plan": plan}


def by_run(rep):
    return {r["run"]: r for r in rep["per_run"]}


def test_cap_hit_with_abort_error_is_a_failure_not_infra(bench):
    bench["mk"]("s-t1-vanilla-r0", "vanilla")
    bench["mk"]("s-t1-stratum-v2-r0", "stratum-v2", passed=False, failure="timeout",
                stop_reason="turn_cap", model_error="RuntimeError: aborted")
    rep = bench["report"]("s-")
    assert by_run(rep)["s-t1-stratum-v2-r0"]["failure_class"] == "timeout"
    assert rep["dropped_pairs"] == {}
    assert rep["primary"]["outcome"] == "quality regression"


def test_regrade_cannot_pass_a_capped_run(bench):
    bench["mk"]("s-t1-vanilla-r0", "vanilla")
    bench["mk"]("s-t1-stratum-v2-r0", "stratum-v2", passed=False, failure="timeout", stop_reason="wall_cap",
                regrade={"passed": True, "failure_class": None})
    assert by_run(bench["report"]("s-"))["s-t1-stratum-v2-r0"]["passed"] is False


def test_infra_failure_then_valid_retry_scores_the_retry(bench):
    bench["mk"]("s-t1-vanilla-r0", "vanilla", tokens=100)
    bench["mk"]("s-t1-stratum-v2-r0", "stratum-v2", passed=False, failure="infra_error", model_error="HTTPError: 502")
    bench["mk"]("s-t1-stratum-v2-r0-retry1", "stratum-v2", tokens=30, cost=0.5, wall=5.0)
    rep = bench["report"]("s-")
    assert by_run(rep)["s-t1-stratum-v2-r0-retry1"]["scored"] and not by_run(rep)["s-t1-stratum-v2-r0"]["scored"]
    assert rep["primary"]["R_tok"] == pytest.approx(0.30)
    assert rep["primary"]["outcome"] == "meets target"


def test_double_infra_failure_drops_the_pair_for_all_arms(bench):
    bench["mk"]("s-t1-vanilla-r0", "vanilla")
    bench["mk"]("s-t1-rtk-r0", "rtk")
    bench["mk"]("s-t1-stratum-v2-r0", "stratum-v2", passed=False, failure="infra_error", model_error="HTTPError: 502")
    bench["mk"]("s-t1-stratum-v2-r0-retry1", "stratum-v2", result=False)  # the runner died
    bench["mk"]("s-t1-vanilla-r1", "vanilla", tokens=100)
    bench["mk"]("s-t1-rtk-r1", "rtk", tokens=80)
    bench["mk"]("s-t1-stratum-v2-r1", "stratum-v2", tokens=50, cost=0.5, wall=5.0)
    rep = bench["report"]("s-")
    assert rep["dropped_pairs"] == {"t1 r0": "infra-incomplete"}
    assert rep["unfinished_runs"] == ["s-t1-stratum-v2-r0-retry1"]
    assert rep["primary"]["pairs"] == 1 and rep["secondary_vs_rtk"]["pairs"] == 1
    assert rep["secondary_vs_rtk"]["R_tok"] == pytest.approx(50 / 80)


def test_retry_after_a_valid_result_is_a_deviation_and_never_scored(bench):
    bench["mk"]("s-t1-vanilla-r0", "vanilla")
    bench["mk"]("s-t1-stratum-v2-r0", "stratum-v2", passed=False, failure="test_fail")
    bench["mk"]("s-t1-stratum-v2-r0-retry1", "stratum-v2")
    rep = bench["report"]("s-")
    assert len(rep["protocol_deviations"]) == 1 and "s-t1-stratum-v2-r0-retry1" in rep["protocol_deviations"][0]
    assert by_run(rep)["s-t1-stratum-v2-r0"]["scored"] and not by_run(rep)["s-t1-stratum-v2-r0-retry1"]["scored"]
    assert rep["primary"]["outcome"] == "quality regression"


def test_a_planned_cell_without_a_run_blocks_classification(bench):
    bench["plan"]("s", [(0, "t1", "vanilla"), (0, "t1", "stratum-v2"), (0, "t2", "vanilla"), (0, "t2", "stratum-v2")])
    bench["mk"]("s-t1-vanilla-r0", "vanilla")
    bench["mk"]("s-t1-stratum-v2-r0", "stratum-v2", tokens=30, cost=0.5, wall=5.0)
    bench["mk"]("s-t2-vanilla-r0", "vanilla")
    rep = bench["report"]("s")
    assert rep["planned_cells_without_run"] == ["t2 stratum-v2 r0"]
    assert rep["primary"]["outcome"].startswith("not classified: incomplete batch")
    assert bench["report"]("s", dev=True)["primary"]["outcome"] == "meets target"


@pytest.mark.parametrize("tokens,cost,wall,outcome", [
    (40, 0.9, 9.0, "meets target"),
    (41, 0.9, 9.0, "reduction below target"),
    (30, 1.1, 9.0, "reduction, but the cost or wall co-gate failed"),
    (30, 0.9, 10.0, "reduction, but the cost or wall co-gate failed"),
    (100, 0.9, 9.0, "no reduction"),
])
def test_outcome_classes(bench, tokens, cost, wall, outcome):
    bench["mk"]("s-t1-vanilla-r0", "vanilla", tokens=100, cost=1.0, wall=10.0)
    bench["mk"]("s-t1-stratum-v2-r0", "stratum-v2", tokens=tokens, cost=cost, wall=wall)
    assert bench["report"]("s-")["primary"]["outcome"] == outcome


def test_an_infra_failure_awaiting_its_retry_blocks_classification(bench):
    bench["mk"]("s-t1-vanilla-r0", "vanilla")
    bench["mk"]("s-t1-stratum-v2-r0", "stratum-v2", passed=False, failure="infra_error", model_error="HTTPError: 502")
    bench["mk"]("s-t2-vanilla-r0", "vanilla", unit="t2")
    bench["mk"]("s-t2-stratum-v2-r0", "stratum-v2", unit="t2", tokens=30, cost=0.5, wall=5.0)
    rep = bench["report"]("s-")
    assert rep["cells_awaiting_retry"] == ["t1 stratum-v2 r0"]
    assert rep["dropped_pairs"] == {"t1 r0": "infrastructure failure awaiting its retry"}
    assert rep["primary"]["outcome"].startswith("not classified: incomplete batch")
    assert bench["report"]("s-", dev=True)["primary"]["pairs"] == 1


def test_regraded_sequence_issues_replace_the_original_issue_grades(bench, tmp_path):
    issue = lambda ok: {"task_id": "i1", "snapshot": {"passed": ok}, "final": {"passed": ok}}  # noqa: E731
    for variant, ok in (("vanilla", True), ("stratum-v2", False)):
        rd = tmp_path / "runs" / f"q-seq-a-{variant}-r0"
        rd.mkdir()
        (rd / "run-config.json").write_text(json.dumps({"sequence": "/x/tasks/seq-a/sequence.json", "variant": variant}))
        (rd / "result.json").write_text(json.dumps({
            "variant": variant, "passed": ok, "grade": {"failure_class": None if ok else "test_fail", "issues": [issue(ok)]},
            "metrics": {"total_tokens": 100, "recomputed_cost_usd": 1.0, "wall_seconds": 10.0}}))
    (tmp_path / "runs" / "q-seq-a-stratum-v2-r0" / "regrade.json").write_text(json.dumps(
        {"regrade": {"passed": True, "failure_class": None, "issues": [issue(True)]}}))
    rep = bench["report"]("q-")
    assert rep["sequences"]["issues"]["seq-a stratum-v2 r0"] == [{"task": "i1", "snapshot": True, "final": True}]
    assert rep["primary"]["pairs"] == 0 and rep["sequences"]["pairs"] == 1
