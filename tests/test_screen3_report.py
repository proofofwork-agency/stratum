"""Screen 3 (long-session protocol §5): graded outcome classes, U from the sequence-cluster
bootstrap, the option-A quality rule (total final passes below vanilla's minus 3), the wall
co-gate, the minimum-data rule and the budget events reported as a secondary."""

import json

import pytest

from evals.gate_v1 import metrics, screen_report as S, screen3_report as S3

TREAT = "stratum-1_1"


@pytest.fixture()
def bench(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "BENCH", tmp_path)
    monkeypatch.setattr(S3, "BENCH", tmp_path)
    (tmp_path / "runs").mkdir()
    (tmp_path / "batches").mkdir()

    def mk(seq, variant, rep, tokens, wall=10.0, finals=(True, True, True), cost=None, budget=(), extra=(), starts=True):
        rd = tmp_path / "runs" / f"s3-{seq}-{variant}-r{rep}"
        rd.mkdir()
        (rd / "run-config.json").write_text(json.dumps({"sequence": f"/x/tasks/{seq}/sequence.json", "variant": variant}))
        issues = [{"task_id": f"{seq}-i{k}", "snapshot": {"passed": ok}, "final": {"passed": ok}, "metrics": {"provider_turns": 20}}
                  for k, ok in enumerate(finals, 1)]
        (rd / "result.json").write_text(json.dumps({
            "variant": variant, "passed": all(finals), "grade": {"failure_class": None if all(finals) else "test_fail", "issues": issues},
            "metrics": {"total_tokens": tokens, "recomputed_cost_usd": cost if cost is not None else tokens / 1000, "wall_seconds": wall}}))
        (rd / "events.jsonl").write_text("".join(json.dumps({"kind": "issue_start", "at_utc": f"2026-09-26T01:0{k}:00+00:00"}) + "\n"
                                                 for k in range(len(finals))) if starts else "")
        # a budget event (issue, event, turns) lands 30 s into its issue; issue 0 means 30 s before issue 1
        (rd / "ctx-telemetry.jsonl").write_text("".join(json.dumps({"kind": "budget", "event": e, "turns": t,
                                                                    "t": 1790384400000 + (i - 1) * 60000 + 30000}) + "\n"
                                                        for i, e, t in budget) + "".join(json.dumps(x) + "\n" for x in extra))

    def plan(seqs, repeats=2):
        arms = {}
        for v in ("vanilla", TREAT):
            arms[v] = tmp_path / f"{v}.json"
            arms[v].write_text(json.dumps({"name": "stratum" if v == TREAT else v, "variant": v}))
        (tmp_path / "batches" / "s3-plan.json").write_text(json.dumps(
            [{"repeat": rep, "task": f"/x/tasks/{q}", "arm": str(arms[v])} for q in seqs for rep in range(repeats) for v in arms]))

    def report(dev=False, with_plan=True):
        if with_plan and not (tmp_path / "batches" / "s3-plan.json").exists():
            plan(sorted({d.name.split("-")[1] for d in (tmp_path / "runs").iterdir()}))
        out = tmp_path / "r.json"
        S3.main(["s3", "--json", str(out), *(["--dev"] if dev else [])])
        return json.loads(out.read_text())

    return {"mk": mk, "report": report, "plan": plan, "tmp": tmp_path}


def six(bench, ratios, wall_v=100.0, wall_t=50.0, repeats=2):
    for k, r in enumerate(ratios):
        for rep in range(repeats):
            bench["mk"](f"seq{k}", "vanilla", rep, 1000, wall=wall_v)
            bench["mk"](f"seq{k}", TREAT, rep, int(1000 * r), wall=wall_t)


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
            for k, r in enumerate(ratios) for _ in range(2) for arm, t, w in (("vanilla", 1000, 100.0), (TREAT, int(1000 * r), 50.0))]
    expected = 1 + metrics.paired_summary(rows, "vanilla", TREAT)["cluster_bootstrap_95pct"]["total_tokens"][1] / 100
    assert p["U"] == pytest.approx(expected)
    assert p["R_tok"] < p["U"] < 1.0


def lose(bench, losses):
    """Six sequences at 0.3; the treatment fails issue 3 in the first `losses` (sequence, repeat) cells."""
    cells = [(k, rep) for k in range(6) for rep in range(2)]
    for n, (k, rep) in enumerate(cells):
        bench["mk"](f"seq{k}", "vanilla", rep, 1000, wall=100.0)
        bench["mk"](f"seq{k}", TREAT, rep, 300, wall=50.0, finals=(True, True, n >= losses))


def test_three_fewer_final_passes_is_within_the_margin(bench):
    lose(bench, 3)
    p = bench["report"]()["primary"]
    assert p["quality"]["vanilla_final_passes"] == 36 and p["quality"]["treatment_final_passes"] == 33
    assert p["quality"]["difference"] == -3 and p["quality"]["regression"] is False
    assert p["outcome"] == "confirms a ≥60% saving"


def test_four_fewer_final_passes_is_a_quality_regression(bench):
    lose(bench, 4)
    p = bench["report"]()["primary"]
    assert p["quality"]["difference"] == -4 and p["quality"]["regression"] is True
    assert p["outcome"] == "quality regression"


def test_the_margin_is_on_the_total_not_per_sequence(bench):
    # both repeats of one sequence lose an issue (-2 there), which screen 2's per-sequence gate
    # would have called a regression; under option A it is within the margin.
    six(bench, [0.3] * 5)
    for rep in range(2):
        bench["mk"]("seq5", "vanilla", rep, 1000, wall=100.0)
        bench["mk"]("seq5", TREAT, rep, 300, wall=50.0, finals=(True, True, False))
    p = bench["report"]()["primary"]
    assert p["quality"]["per_sequence"]["seq5"] == {"repeats": 2, "vanilla_final_passes": 6, "treatment_final_passes": 4}
    assert p["outcome"] == "confirms a ≥60% saving"


def test_treatment_gains_do_not_offset_into_a_regression(bench):
    # vanilla fails more than the treatment: no regression, whatever the sign of the difference
    for k in range(6):
        for rep in range(2):
            bench["mk"](f"seq{k}", "vanilla", rep, 1000, wall=100.0, finals=(True, False, False))
            bench["mk"](f"seq{k}", TREAT, rep, 300, wall=50.0)
    p = bench["report"]()["primary"]
    assert p["quality"]["difference"] == 24 and p["outcome"] == "confirms a ≥60% saving"


def test_fewer_than_five_sequences_is_insufficient_data(bench):
    six(bench, [0.3] * 4)
    assert bench["report"]()["primary"]["outcome"] == "not classified: insufficient data"


def test_a_planned_run_without_a_result_blocks_classification(bench):
    six(bench, [0.3] * 6)
    bench["plan"]([f"seq{k}" for k in range(7)])
    assert bench["report"]()["primary"]["outcome"] == "not classified: incomplete batch"
    assert bench["report"](dev=True)["primary"]["outcome"] == "confirms a ≥60% saving"


def test_runs_outside_the_plan_are_never_scored(bench):
    six(bench, [0.3] * 6)
    bench["plan"]([f"seq{k}" for k in range(4)])
    rep = bench["report"]()
    assert rep["primary"]["outcome"] == "not classified: insufficient data"
    assert len(rep["unplanned_runs_not_scored"]) == 8


def test_a_missing_plan_fails_closed(bench):
    six(bench, [0.3] * 6)
    assert bench["report"](with_plan=False)["primary"]["outcome"] == "not classified: no batch plan"
    assert bench["report"](dev=True, with_plan=False)["primary"]["outcome"] == "confirms a ≥60% saving"


def test_budget_events_are_reported_per_issue_and_never_change_the_class(bench):
    six(bench, [0.3] * 5)
    for rep in range(2):
        bench["mk"]("seq5", "vanilla", rep, 1000, wall=100.0)
        bench["mk"]("seq5", TREAT, rep, 300, wall=50.0, budget=[(2, "warn", 70), (2, "block", 80)] if rep == 0 else ())
    rep = bench["report"]()
    tel = rep["treatment_telemetry"]
    assert tel["s3-seq5-stratum-1_1-r0"]["budget_events"] == [{"issue": 2, "event": "warn", "turns": 70},
                                                              {"issue": 2, "event": "block", "turns": 80}]
    assert tel["s3-seq5-stratum-1_1-r0"]["blocked_issues"] == [2] and tel["s3-seq5-stratum-1_1-r0"]["scored"] is True
    assert tel["s3-seq5-stratum-1_1-r1"]["budget_events"] == []
    assert "s3-seq5-vanilla-r0" not in tel
    assert rep["treatment_telemetry_summary"]["blocked_issues"] == 1
    assert rep["primary"]["outcome"] == "confirms a ≥60% saving"
    assert rep["issues"]["seq5 stratum-1_1 r0"][0]["turns"] == 20


def test_issues_solved_after_the_note_on_snapshot_and_final(bench):
    six(bench, [0.3] * 5)
    for rep in range(2):
        bench["mk"]("seq5", "vanilla", rep, 1000, wall=100.0)
    # r0: notes on issues 1 and 3; issue 1 passes, issue 3 fails. r1: a note on issue 2, which passes.
    bench["mk"]("seq5", TREAT, 0, 300, wall=50.0, finals=(True, True, False), budget=[(1, "warn", 70), (3, "warn", 70)])
    bench["mk"]("seq5", TREAT, 1, 300, wall=50.0, budget=[(2, "warn", 71)])
    rep = bench["report"]()
    assert rep["treatment_telemetry"]["s3-seq5-stratum-1_1-r0"]["solved_after_note_final"] == [1]
    assert rep["treatment_telemetry"]["s3-seq5-stratum-1_1-r0"]["issues_with_note"] == [1, 3]
    s = rep["treatment_telemetry_summary"]
    assert (s["issues_with_note"], s["solved_after_note_snapshot"], s["solved_after_note_final"]) == (3, 2, 2)


def test_events_outside_every_issue_are_unmapped_not_issue_one(bench):
    six(bench, [0.3] * 5)
    for rep in range(2):
        bench["mk"]("seq5", "vanilla", rep, 1000, wall=100.0)
    bench["mk"]("seq5", TREAT, 0, 300, wall=50.0, budget=[(0, "warn", 70), (1, "block", 80)])
    bench["mk"]("seq5", TREAT, 1, 300, wall=50.0, budget=[(1, "warn", 70)], starts=False)
    tel = bench["report"]()["treatment_telemetry"]
    assert [e["issue"] for e in tel["s3-seq5-stratum-1_1-r0"]["budget_events"]] == [None, 1]
    assert tel["s3-seq5-stratum-1_1-r0"]["issues_with_note"] == [] and tel["s3-seq5-stratum-1_1-r0"]["unmapped_budget_events"] == 1
    assert [e["issue"] for e in tel["s3-seq5-stratum-1_1-r1"]["budget_events"]] == [None]


def test_an_event_at_an_issue_start_belongs_to_that_issue(bench, tmp_path):
    rd = tmp_path / "run"
    rd.mkdir()
    (rd / "events.jsonl").write_text("".join(json.dumps({"kind": "issue_start", "at_utc": f"2026-09-26T01:0{k}:00+00:00"}) + "\n"
                                             for k in range(3)))
    t2 = 1790384400000 + 60000
    rows = [{"kind": "budget", "event": "warn", "turns": 70, "t": t2}, {"kind": "budget", "event": "warn", "turns": 70, "t": t2 - 1},
            {"kind": "budget", "event": "block", "turns": 80}]
    assert [e["issue"] for e in S3.budget_events(rd, rows)] == [2, 1, None]


def test_p2_decision_kinds_and_archive_readbacks_are_counted(bench):
    six(bench, [0.3] * 5)
    extra = [{"kind": "context", "committed": True, "newDecisions": [{"kind": "aged-result"}, {"kind": "aged-result"}, {"kind": "old-args"}]},
             {"kind": "context", "committed": False, "newDecisions": [{"kind": "earlier-task"}]},
             {"kind": "archive_readback", "tool": "read"}, {"kind": "prefix"}]
    for rep in range(2):
        bench["mk"]("seq5", "vanilla", rep, 1000, wall=100.0)
        bench["mk"]("seq5", TREAT, rep, 300, wall=50.0, extra=extra)
    s = bench["report"]()["treatment_telemetry_summary"]
    assert s["p2_decision_kinds"] == {"aged-result": 4, "old-args": 2}
    assert s["archive_readbacks"] == 2 and s["runs"] == 12
