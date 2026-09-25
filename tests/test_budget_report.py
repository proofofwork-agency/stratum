import json
from pathlib import Path

from evals.gate_v1 import budget_report as B


def jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def run(runs: Path, name: str, unit: str, grades: str, turns: list[int], tokens: int, stop=None, budget=()) -> None:
    d = runs / name
    d.mkdir(parents=True)
    issues = [{"final": {"passed": g == "P"}, "metrics": {"provider_turns": t}} for g, t in zip(grades, turns)]
    (d / "result.json").write_text(json.dumps({"task_id": unit, "stop_reason": stop, "grade": {"issues": issues},
                                               "metrics": {"total_tokens": tokens, "recomputed_cost_usd": tokens / 1e7}}))
    starts = [{"kind": "issue_start", "at_utc": f"2026-09-25T10:0{k}:00+00:00"} for k in range(len(grades))]
    jsonl(d / "events.jsonl", starts)
    # budget events happen during the given issue (1-based): one minute after its start plus 30 s
    jsonl(d / "ctx-telemetry.jsonl", [{"kind": "budget", "event": e, "turns": t, "limit": 80,
                                        "t": 1790330400000 + (i - 1) * 60000 + 30000} for i, e, t in budget])


def test_rules_on_a_small_synthetic_bench(tmp_path):
    runs = tmp_path / ".bench" / "runs"
    # history: issue 2 of seq2-a is reliable (4/4); issue 1 is never solved
    for k in range(2):
        run(runs, f"screen2-seq-seq2-a-vanilla-r{k}", "seq2-a", "FP", [30, 10], 5_000_000)
        run(runs, f"screen2-seq-seq2-a-stratum-v2-r{k}", "seq2-a", "FP", [40, 12], 3_000_000)
    # a starved historical run: its issue 2 must not count against the reliable rate
    run(runs, "pilot-v3-seq2-a-stratum-v3-r0", "seq2-a", "FF", [224, 0], 15_000_000, stop="token_cap")
    # 1.1 runs: one blocked at 80 and ends at 81 (compliant), one fails the reliable issue after a block
    run(runs, "rel-seq2-a-stratum-1_1-r0", "seq2-a", "FP", [81, 9], 2_000_000, budget=[(1, "warn", 70), (1, "block", 80)])
    run(runs, "rel-seq2-a-stratum-1_1-r1", "seq2-a", "FF", [95, 12], 2_500_000,
        budget=[(1, "warn", 70), (1, "block", 80), (1, "abort", 83)])
    rep = B.build(tmp_path / ".bench", "rel", "stratum-1_1", 80)
    assert rep["R1"]["final_passes"] == 1 and rep["R1"]["of"] == 4
    assert [(f["run"], f["issue"], f["prior"]) for f in rep["R2"]["failed_reliable_issues"]] == [("rel-seq2-a-stratum-1_1-r1", 2, "4/4")]
    blocked = rep["R3"]["blocked_tasks"]
    assert [(b["run"], b["compliant"], b["aborted"]) for b in blocked] == [("rel-seq2-a-stratum-1_1-r0", True, False),
                                                                           ("rel-seq2-a-stratum-1_1-r1", False, True)]
    assert rep["R3"]["compliance"] == 0.5 and rep["R3"]["fires"] is True
    unit = rep["per_unit"]["seq2-a"]
    assert unit["tokens_per_run"] == 2_250_000
    assert unit["vanilla"]["tokens_per_run"] == 5_000_000 and unit["stratum-v2"]["runs"] == 2
