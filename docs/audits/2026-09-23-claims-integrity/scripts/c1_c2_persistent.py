"""Claims 1 and 2: recompute persistent session pairs (v16 mixed 5-turn, v20 structural 8-turn)
from raw OMP RPC turn files (off) and Stratum agent-events jsonl (on). Also inspect verifier plans,
rounds, and re-grade final repo states if temp repos still exist."""
import glob
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from omplib import *  # noqa

ROOT = Path("/Users/danillofelanso/projects/proofofworks/ds/stratum")
name = sys.argv[1]  # e.g. omp-v16-persistent-mixed
proto = json.loads((ROOT / f"docs/audits/2026-09-23-{name}-protocol.json").read_text())
res = json.loads((ROOT / f"docs/audits/2026-09-23-{name}-results.json").read_text())
AREA = ROOT / ".stratum" / name
manifest_list = proto.get("task_manifest") or proto.get("tasks")
n = len(manifest_list)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def jsonl_events(path):
    out = []
    for line in Path(path).read_text().splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


arms = {}
per_turn = {"off": [], "on": []}
# OFF arm: RPC turn files
tot = empty()
for t in range(1, n + 1):
    ev = json.loads((AREA / "off" / f"turn-{t}.json").read_text())["events"]
    msgs = assistant_messages_from_events(ev)
    u = usage_of(msgs)
    tot = merge(tot, u)
    models = sorted({(m.get("provider"), m.get("model")) for m in msgs})
    tools = [e.get("tool_name") for e in ev if e.get("type") == "tool_execution_start"]
    per_turn["off"].append({"turn": t, "tokens": u["totalTokens"], "calls": u["calls"], "tools": tools, "models": models, "ctx_peak": max(u["ctx"]) if u["ctx"] else 0})
arms["off"] = summarize(tot)

# ON arm: agent-events jsonl across all rounds
tot = empty()
for t in range(1, n + 1):
    files = sorted(glob.glob(str(AREA / "on" / f"turn-{t}" / "coding-runs" / "**" / "agent-events-*.jsonl"), recursive=True))
    tu = empty()
    for f in files:
        ev = jsonl_events(f)
        msgs = assistant_messages_from_events(ev)
        tu = merge(tu, usage_of(msgs))
    tot = merge(tot, tu)
    stdout = json.loads((AREA / "on" / f"turn-{t}" / "stdout.json").read_text() or "{}")
    plan = json.loads((AREA / "on" / f"turn-{t}" / "plan.json").read_text())
    spec = json.loads((AREA / "on" / f"turn-{t}" / "spec.json").read_text())
    rounds = stdout.get("rounds", [])
    per_turn["on"].append({"turn": t, "tokens": tu["totalTokens"], "calls": tu["calls"], "event_files": len(files),
                           "status": stdout.get("status"), "rounds": len(rounds),
                           "round_usage_tokens": sum((r.get("usage") or {}).get("totalTokens", 0) for r in rounds),
                           "model_tokens_field": stdout.get("model_tokens"),
                           "local_compile": stdout.get("local_compile") or stdout.get("compiler") or None,
                           "plan_cases": [c["name"] for c in plan.get("cases", [])],
                           "plan_expected_is_answer_hash": any(c["name"] == "expected_hash" for c in plan.get("cases", [])),
                           "max_rounds": spec.get("max_rounds"), "ctx_peak": max(tu["ctx"]) if tu["ctx"] else 0,
                           "receipts_passed": [r.get("passed") for r in stdout.get("receipts", [])]})
arms["on"] = summarize(tot)

rows = res["rows"]
for arm in ("off", "on"):
    arms[arm]["passed_rows"] = sum(1 for r in rows if r["arm"] == arm and r.get("success"))
    arms[arm]["sum_elapsed"] = round(sum(r["elapsed_seconds"] for r in rows if r["arm"] == arm), 3)
    arms[arm]["row_tokens"] = sum(r["usage"]["totalTokens"] for r in rows if r["arm"] == arm)
    arms[arm]["row_tools"] = sum(len(r.get("tool_calls", [])) for r in rows if r["arm"] == arm)
    arms[arm]["cumulative_last"] = [r.get("cumulative_passed") for r in rows if r["arm"] == arm][-1]

print(json.dumps(arms, indent=1, default=list))
print(json.dumps(per_turn, indent=1, default=list))
a, b = arms["off"], arms["on"]
for k in ("totalTokens", "cost", "sum_elapsed", "uncached_in_plus_out", "cacheRead", "peak_ctx", "mean_ctx", "calls"):
    print(k, a[k], b[k], pct(b[k], a[k]))
# per-turn paired times
offt = [r["elapsed_seconds"] for r in rows if r["arm"] == "off"]
ont = [r["elapsed_seconds"] for r in rows if r["arm"] == "on"]
d = [y - x for x, y in zip(offt, ont)]
print("per-turn time diffs on-off:", [round(x, 1) for x in d], "sign p", sign_test_p(d), "wilcoxon", wilcoxon_signed_rank_exact(d))
offk = [r["usage"]["totalTokens"] for r in rows if r["arm"] == "off"]
onk = [r["usage"]["totalTokens"] for r in rows if r["arm"] == "on"]
dk = [y - x for x, y in zip(offk, onk)]
print("per-turn token diffs on-off:", dk, "sign p", sign_test_p(dk), "wilcoxon", wilcoxon_signed_rank_exact(dk))

# Re-grade final repo states if temp repos exist
exp = {m["source"]: m["expected_sha256"] for m in manifest_list if "source" in m}
for arm in ("off", "on"):
    p = AREA / arm / "repo-path.txt"
    if p.exists():
        repo = Path(p.read_text().strip())
        if repo.exists():
            got = {f.name: sha(f.read_bytes()) for f in repo.iterdir() if f.is_file()}
            ok = {k: got.get(k) == v for k, v in exp.items()}
            print("REGRADE final repo", arm, repo, sum(ok.values()), "/", len(ok), ok)
        else:
            print("REGRADE", arm, "temp repo gone", repo)
