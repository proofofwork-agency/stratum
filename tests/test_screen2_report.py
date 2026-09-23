"""Screen 2 (long-session protocol §5): graded outcome classes, U from the sequence-cluster
bootstrap, the final-issue quality gate, the wall co-gate and the minimum-data rule."""

import json

import pytest

from evals.gate_v1 import metrics, screen_report as S, screen2_report as S2


@pytest.fixture()
def bench(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "BENCH", tmp_path)
    monkeypatch.setattr(S2, "BENCH", tmp_path)
    (tmp_path / "runs").mkdir()
    (tmp_path / "batches").mkdir()

    def mk(seq, variant, rep, tokens, wall=10.0, finals=(True, True, True), cost=None):
        rd = tmp_path / "runs" / f"s2-{seq}-{variant}-r{rep}"
        rd.mkdir()
        (rd / "run-config.json").write_text(json.dumps({"sequence": f"/x/tasks/{seq}/sequence.json", "variant": variant}))
        issues = [{"task_id": f"{seq}-i{k}", "snapshot": {"passed": ok}, "final": {"passed": ok}} for k, ok in enumerate(finals, 1)]
        (rd / "result.json").write_text(json.dumps({
            "variant": variant, "passed": all(finals), "grade": {"failure_class": None if all(finals) else "test_fail", "issues": issues},
            "metrics": {"total_tokens": tokens, "recomputed_cost_usd": cost if cost is not None else tokens / 1000, "wall_seconds": wall}}))

    def plan(seqs, repeats=2):
        arms = {}
        for v in ("vanilla", "stratum-v2"):
            arms[v] = tmp_path / f"{v}.json"
            arms[v].write_text(json.dumps({"name": v, "variant": v}))
        (tmp_path / "batches" / "s2-plan.json").write_text(json.dumps(
            [{"repeat": rep, "task": f"/x/tasks/{q}", "arm": str(arms[v])} for q in seqs for rep in range(repeats) for v in arms]))

    def report(dev=False, with_plan=True):
        if with_plan and not (tmp_path / "batches" / "s2-plan.json").exists():
            plan(sorted({d.name.split("-")[1] for d in (tmp_path / "runs").iterdir()}))
        out = tmp_path / "r.json"
        S2.main(["s2", "--json", str(out), *(["--dev"] if dev else [])])
        return json.loads(out.read_text())

    return {"mk": mk, "report": report, "plan": plan, "tmp": tmp_path}


def six(bench, ratios, wall_v=100.0, wall_t=50.0, repeats=2):
    for k, r in enumerate(ratios):
        for rep in range(repeats):
            bench["mk"](f"seq{k}", "vanilla", rep, 1000, wall=wall_v)
            bench["mk"](f"seq{k}", "stratum-v2", rep, int(1000 * r), wall=wall_t)


def test_constant_half_confirms_a_30pct_saving(bench):
    six(bench, [0.5] * 6)
    p = bench["report"]()["primary"]
    assert p["R_tok"] == pytest.approx(0.5) and p["U"] == pytest.approx(0.5)
    assert p["outcome"] == "confirms a ≥30% saving"


def test_constant_030_confirms_a_60pct_saving(bench):
    six(bench, [0.3] * 6)
    assert bench["report"]()["primary"]["outcome"] == "confirms a ≥60% saving"


def test_wall_co_gate_blocks_every_confirmation(bench):
    six(bench, [0.3] * 6, wall_v=50.0, wall_t=50.0)
    assert bench["report"]()["primary"]["outcome"] == "saving not confirmed"


def test_u_is_the_upper_end_of_the_sequence_cluster_bootstrap(bench):
    ratios = [0.5, 0.6, 0.9, 0.95, 0.7, 0.8]
    six(bench, ratios)
    p = bench["report"]()["primary"]
    rows = [{"task_id": f"seq{k}", "arm": arm, "passed": True, "metrics": {"total_tokens": t, "recomputed_cost_usd": 0.0, "wall_seconds": w}}
            for k, r in enumerate(ratios) for _ in range(2) for arm, t, w in (("vanilla", 1000, 100.0), ("stratum-v2", int(1000 * r), 50.0))]
    expected = 1 + metrics.paired_summary(rows, "vanilla", "stratum-v2")["cluster_bootstrap_95pct"]["total_tokens"][1] / 100
    assert p["U"] == pytest.approx(expected)
    assert p["R_tok"] < p["U"] < 1.0
    assert p["outcome"] == ("confirms a ≥30% saving" if p["U"] <= 0.70 else "confirms a saving")


def test_fewer_final_passes_on_one_sequence_is_a_quality_regression(bench):
    six(bench, [0.3] * 5, repeats=2)
    for rep in range(2):
        bench["mk"]("seq5", "vanilla", rep, 1000, wall=100.0)
        bench["mk"]("seq5", "stratum-v2", rep, 300, wall=50.0, finals=(True, True, rep == 0))
    p = bench["report"]()["primary"]
    assert p["quality"]["seq5"] == {"repeats": 2, "vanilla_final_passes": 6, "stratum_v2_final_passes": 5, "regression": True}
    assert p["outcome"] == "quality regression"


def test_fewer_than_five_sequences_is_insufficient_data(bench):
    six(bench, [0.3] * 4)
    assert bench["report"]()["primary"]["outcome"] == "not classified: insufficient data"


def test_a_planned_run_without_a_result_blocks_classification(bench):
    six(bench, [0.3] * 6)
    arms = {}
    for v in ("vanilla", "stratum-v2"):
        arms[v] = bench["tmp"] / f"{v}.json"
        arms[v].write_text(json.dumps({"name": v, "variant": v}))
    plan = [{"repeat": rep, "task": f"/x/tasks/seq{k}", "arm": str(arms[v])} for k in range(7) for rep in range(2) for v in arms]
    (bench["tmp"] / "batches" / "s2-plan.json").write_text(json.dumps(plan))
    assert bench["report"]()["primary"]["outcome"] == "not classified: incomplete batch"
    assert bench["report"](dev=True)["primary"]["outcome"] == "confirms a ≥60% saving"


def test_runs_outside_the_plan_are_never_scored(bench):
    # Codex repro: 4 planned sequences plus 2 unplanned ones must stay "insufficient data".
    six(bench, [0.3] * 6)
    bench["plan"]([f"seq{k}" for k in range(4)])
    rep = bench["report"]()
    assert rep["primary"]["outcome"] == "not classified: insufficient data"
    assert len(rep["unplanned_runs_not_scored"]) == 8


def test_a_missing_plan_fails_closed(bench):
    six(bench, [0.3] * 6)
    assert bench["report"](with_plan=False)["primary"]["outcome"] == "not classified: no batch plan"
    assert bench["report"](dev=True, with_plan=False)["primary"]["outcome"] == "confirms a ≥60% saving"
