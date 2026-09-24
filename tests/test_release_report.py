import json
from pathlib import Path

from evals.gate_v1 import release_report as R
from evals.gate_v1 import screen_report as S

HINT = ("[stratum: requirement docs that mention this task (local text search; unverified): "
        "docs/tickets/V2-048.md (PRODUCTION_EVIDENCE_MISSING, append_custody_report, +3) · "
        "docs/tickets/V2-039.md (append_custody_report, admit_x_y) — if one of them specifies this task, read it before editing.]")


def jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def call(name: str, **args) -> dict:
    return {"message": {"role": "assistant", "content": [{"type": "toolCall", "id": name + str(len(args)), "name": name, "arguments": args}]}}


def test_spec_hits_followed_counts_only_documents_opened_in_the_hinted_issue(tmp_path):
    jsonl(tmp_path / "transcript.jsonl", [
        {"message": {"role": "user", "content": "issue one"}},
        {"message": {"role": "custom", "customType": "stratum-briefing", "content": "[stratum repo card: x]"}},
        call("grep", pattern="foo", path="src"),
        {"message": {"role": "user", "content": "issue two"}},
        {"message": {"role": "custom", "customType": "stratum-briefing", "content": HINT}},
        call("grep", pattern="append_custody_report", path="src"),
        call("read", path="/tmp/ws/docs/tickets/V2-048.md"),
        {"message": {"role": "user", "content": "issue three"}},
        {"message": {"role": "custom", "customType": "stratum-briefing", "content": HINT}},
        call("read", path="src/a.py"),
    ])
    out = R.spec_hits_followed(tmp_path)
    assert out == [
        {"issue": 2, "docs": ["docs/tickets/V2-048.md", "docs/tickets/V2-039.md"], "opened": ["docs/tickets/V2-048.md"]},
        {"issue": 3, "docs": ["docs/tickets/V2-048.md", "docs/tickets/V2-039.md"], "opened": []},
    ]


def test_lever_check_reads_start_record_card_and_errors(tmp_path):
    jsonl(tmp_path / "ctx-telemetry.jsonl", [
        {"kind": "start", "version": "1.0.0", "slim": True, "parallel": True, "card": True, "testHint": True,
         "specHits": True, "briefing": False, "tailGuard": "off", "warnings": []},
        {"kind": "spechits", "chars": 0}, {"kind": "spechits", "chars": 300},
        {"kind": "testhint"}, {"kind": "project"}, {"kind": "context", "committed": True}, {"kind": "context", "committed": False},
        {"kind": "error", "where": "context", "error": "boom"},
    ])
    jsonl(tmp_path / "transcript.jsonl", [
        {"message": {"role": "user", "content": "task"}},
        {"message": {"role": "custom", "customType": "stratum-briefing", "content": "[stratum repo card: detected]"}},
    ])
    lv = R.lever_check(tmp_path)
    assert lv["start"]["version"] == "1.0.0" and lv["card_injected"] is True
    assert (lv["spechits_records"], lv["spechits_nonempty"], lv["testhints"], lv["projections"], lv["checkpoints"]) == (2, 1, 1, 1, 1)
    assert lv["errors"] == [{"kind": "error", "where": "context", "error": "boom"}]


def run_dir(runs: Path, run_id: str, unit: str, variant: str, issues: str, tokens: int) -> None:
    rd = runs / run_id
    rd.mkdir(parents=True)
    (rd / "run-config.json").write_text(json.dumps({"sequence": f"/b/tasks/dev/{unit}/sequence.json", "variant": variant}))
    grade = {"issues": [{"final": {"passed": c == "P"}} for c in issues]}
    metrics = {"total_tokens": tokens, "recomputed_cost_usd": tokens / 1e7, "uncached_input_plus_output": tokens // 20,
               "provider_turns": tokens // 100_000, "wall_seconds": tokens / 1000}
    (rd / "result.json").write_text(json.dumps({"passed": issues == "PPP", "grade": grade, "metrics": metrics}))
    jsonl(rd / "ctx-telemetry.jsonl", [{"kind": "start", "version": "1.0.0"}] if variant != "vanilla" else [])
    jsonl(rd / "transcript.jsonl", [])


def test_quality_rule_flags_stop_ship_at_minus_four_and_lists_lost_issues(tmp_path, monkeypatch):
    bench = tmp_path / ".bench"
    (bench / "batches").mkdir(parents=True)
    arms = tmp_path / "arms"
    arms.mkdir()
    (arms / "rc.json").write_text(json.dumps({"name": "stratum", "variant": "stratum-1.0"}))
    (arms / "vanilla.json").write_text(json.dumps({"name": "vanilla"}))
    plan = []
    for unit in ("seq-a", "seq-b"):
        for arm in ("rc", "vanilla"):
            plan.append({"task": f"/b/tasks/dev/{unit}", "arm": str(arms / f"{arm}.json"), "repeat": 0})
    (bench / "batches" / "rel-plan.json").write_text(json.dumps(plan))
    runs = bench / "runs"
    run_dir(runs, "rel-seq-a-stratum-1.0-r0", "seq-a", "stratum-1.0", "FFF", 1_000_000)
    run_dir(runs, "rel-seq-a-vanilla-r0", "seq-a", "vanilla", "PPP", 2_000_000)
    run_dir(runs, "rel-seq-b-stratum-1.0-r0", "seq-b", "stratum-1.0", "PFP", 1_000_000)
    run_dir(runs, "rel-seq-b-vanilla-r0", "seq-b", "vanilla", "PPP", 1_000_000)
    monkeypatch.setattr(S, "BENCH", bench)
    rep = R.build(bench, "rel", "stratum-1.0")
    q = rep["quality"]
    assert (q["rc_final_passes"], q["vanilla_final_passes"], q["difference"]) == (2, 6, -4)
    assert q["stop_ship"] is True and q["attribution_needed"] is True
    assert q["issues_vanilla_passed_rc_failed"] == [
        "seq-a issue 1 (rel-seq-a-stratum-1.0-r0)", "seq-a issue 2 (rel-seq-a-stratum-1.0-r0)",
        "seq-a issue 3 (rel-seq-a-stratum-1.0-r0)", "seq-b issue 2 (rel-seq-b-stratum-1.0-r0)"]
    assert abs(rep["ratios_rc_over_vanilla"]["tokens"] - 2 / 3) < 1e-9
    assert rep["stability"]["stop_ship"] is False
