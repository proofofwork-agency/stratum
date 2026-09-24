"""Synthetic DEV pilot report tests; no live runs or model calls."""

import json
from pathlib import Path

from evals.gate_v1 import pilot_report as P


def put(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def jl(path: Path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def fixture(tmp_path):
    bench = tmp_path / ".bench"
    for arm in P.ARMS:
        put(bench / "config" / "arms" / f"{arm}.json", {"name": arm, "variant": arm})
    for batch, arms in ((P.CONTROL, P.ARMS[:2]), (P.PILOT, ("stratum-v3",))):
        plan = [{"task": f"../.bench/tasks/dev/{unit}", "arm": f"../.bench/config/arms/{arm}.json", "repeat": rep}
                for unit in P.UNITS for rep in range(2) for arm in arms]
        put(bench / "batches" / f"{batch}-plan.json", plan)
    return bench


def run(bench, batch, unit, arm, rep, tokens=100, finals=(True, True, True), retry=None, finished=True):
    name = f"{batch}-{unit}-{arm}-r{rep}" + (f"-retry{retry}" if retry is not None else "")
    rd = bench / "runs" / name
    put(rd / "run-config.json", {"sequence": f"/tasks/{unit}/sequence.json", "variant": arm})
    if finished:
        issues = [{"task_id": f"{unit}-i{k}", "final": {"passed": ok}} for k, ok in enumerate(finals, 1)]
        put(rd / "result.json", {"passed": all(finals), "grade": {"issues": issues, "failure_class": None},
                                 "metrics": {"total_tokens": tokens, "recomputed_cost_usd": tokens / 1000,
                                             "uncached_input_plus_output": tokens // 2, "provider_turns": 10,
                                             "wall_seconds": 20, "timing": {"provider_latency_seconds": 12, "tool_seconds": 4}}})
    return rd


def test_matched_ratios_and_stop_rule(tmp_path):
    bench = fixture(tmp_path)
    for unit in P.UNITS:
        for rep in range(2):
            run(bench, P.CONTROL, unit, "vanilla", rep, 200)
            run(bench, P.CONTROL, unit, "stratum-v2", rep, 100)
            run(bench, P.PILOT, unit, "stratum-v3", rep, 80,
                finals=(True, True, False) if unit == P.UNITS[0] else (True, True, True))
    report = P.build_report(bench)
    assert report["overall_ratios"]["vanilla"]["tokens"] == .4
    assert report["overall_ratios"]["stratum-v2"]["tokens"] == .8
    assert report["overall_ratios"]["stratum-v2"]["pairs"] == 10
    assert report["stop_rule"] == {"regressions": [P.UNITS[0]], "pending": []}
    assert report["per_sequence"][P.UNITS[0]]["arms"]["stratum-v3"]["final_passes"] == 4


def test_partial_and_retry_do_not_bias_matches(tmp_path):
    bench = fixture(tmp_path)
    unit = P.UNITS[0]
    run(bench, P.CONTROL, unit, "vanilla", 0, 200)
    run(bench, P.CONTROL, unit, "stratum-v2", 0, 100)
    run(bench, P.PILOT, unit, "stratum-v3", 0, finished=False)
    run(bench, P.PILOT, unit, "stratum-v3", 0, 80, retry=1)
    report = P.build_report(bench)
    assert report["overall_ratios"]["stratum-v2"]["pairs"] == 1
    assert report["overall_ratios"]["stratum-v2"]["tokens"] == .8
    assert report["per_sequence"][unit]["stop_rule"]["regression"] is None
    assert unit in report["stop_rule"]["pending"]


def test_telemetry_fire_card_and_archive_read(tmp_path):
    bench = fixture(tmp_path)
    unit = P.UNITS[0]
    rd = run(bench, P.PILOT, unit, "stratum-v3", 0)
    jl(rd / "ctx-telemetry.jsonl", [{"t": 3000, "kind": "context", "committed": True, "decisions": 2},
                                    {"t": 3500, "kind": "tailguard", "names": ["test_a"]}])
    jl(rd / "events.jsonl", [{"at_utc": "1970-01-01T00:00:01Z", "kind": "issue_start", "issue_id": f"{unit}-i1"},
                              {"at_utc": "1970-01-01T00:00:02Z", "kind": "provider_response", "issue_id": f"{unit}-i1"}])
    jl(rd / "transcript.jsonl", [{"message": {"role": "custom", "customType": "stratum-briefing",
                                              "content": "written requirements: docs/tickets/"}},
                                 {"message": {"role": "assistant", "content": [{"type": "toolCall", "name": "bash",
                                                                             "arguments": {"command": "cat /tmp/ctx-archive/x.txt"}}]}}])
    t = P.telemetry(rd, P.S.load_run(rd, {}))
    assert t["card_has_written_requirements"] is True
    assert t["tailguard_fires"] == [{"issue": f"{unit}-i1", "turn": 1, "names": ["test_a"], "solved_afterwards": True}]
    assert t["checkpoints"] == 1 and len(t["archive_reads_back"]) == 1
    assert t["boundary_earlier_task_stubs"] == 0
    assert t["decision_kinds_reconstructed_by_replay"]["source"] == "reconstructed by replay"


def test_replay_reconstructs_earlier_task_decision(tmp_path):
    bench = fixture(tmp_path)
    rd = run(bench, P.PILOT, P.UNITS[0], "stratum-v3", 0)
    cfg = json.loads((rd / "run-config.json").read_text())
    cfg["ctx_env"] = {"STRATUM_CTX_CONFIG": json.dumps({"evictAtUserBoundary": True,
                                                        "boundaryProtectRecent": 0,
                                                        "protectRecentAssistant": 1,
                                                        "minResultChars": 10,
                                                        "checkpointMinTokens": 1,
                                                        "checkpointMinFraction": 0,
                                                        "horizonFactor": 100})}
    put(rd / "run-config.json", cfg)
    messages = [
        {"role": "user", "content": "issue one"},
        {"role": "assistant", "content": [{"type": "toolCall", "id": "c1", "name": "bash", "arguments": {"command": "test"}}]},
        {"role": "toolResult", "toolCallId": "c1", "content": [{"type": "text", "text": "x" * 8000}]},
        {"role": "assistant", "content": [{"type": "text", "text": "done one"}]},
        {"role": "user", "content": "issue two"},
        {"role": "assistant", "content": [{"type": "text", "text": "working"}]},
    ]
    jl(rd / "transcript.jsonl", [{"message": m} for m in messages])
    replay = P.replay_decisions(rd)
    assert replay["kinds"]["earlier-task"] == 1
    assert replay["checkpoints"] >= 1
