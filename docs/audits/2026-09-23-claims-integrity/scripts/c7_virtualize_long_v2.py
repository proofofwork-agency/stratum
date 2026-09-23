"""Claim 7: recompute result-virtualize V2 21-turn pair from raw per-turn event files."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from omplib import *  # noqa

ROOT = Path("/Users/danillofelanso/projects/proofofworks/ds/stratum")
AREA = ROOT / ".stratum" / (sys.argv[1] if len(sys.argv) > 1 else "omp-result-virtualize-long-v2-pair")
ARMS = sys.argv[2].split(",") if len(sys.argv) > 2 else ["ordinary", "virtualized"]
RESULTS = ROOT / "docs/audits" / (sys.argv[3] if len(sys.argv) > 3 else "2026-09-23-omp-result-virtualize-long-v2-pair-results.json")


def sha(b):
    return hashlib.sha256(b).hexdigest()


# Recreate expected answers deterministically from the generator in the eval script
expected = {}
for i in range(1, 19):
    expected[i] = sha(f"native-compaction-value-{i}".encode())[:16]
backups = {i: sha(f"native-compaction-backup-{i}".encode())[:16] for i in range(1, 19)}
for turn, idx in zip((19, 20, 21), (1, 9, 18)):
    expected[turn] = backups[idx]

res = json.loads(RESULTS.read_text())
rows = {(r["arm"], r["turn"]): r for r in res["rows"]}

out = {}
per_turn = {}
for arm in ARMS:
    tot = empty()
    passes = 0
    reads = 0
    recall_tools = []
    per_turn[arm] = []
    for t in range(1, 22):
        f = AREA / arm / f"turn-{t:02}.json"
        ev = json.loads(f.read_text())["events"]
        msgs = assistant_messages_from_events(ev)
        u = usage_of(msgs)
        tot = merge(tot, u)
        # final assistant text
        final = ""
        for m in msgs:
            for c in m.get("content", []):
                if c.get("type") == "text":
                    final = c["text"]
        ans = final.strip().strip("`\"' ")
        ok = ans == expected[t]
        passes += ok
        tools = [e.get("tool_name") for e in ev if e.get("type") == "tool_execution_start"]
        reads += tools.count("read")
        if t >= 19:
            recall_tools.append(tools)
        models = sorted({(m.get("provider"), m.get("model")) for m in msgs})
        row = rows[(arm, t)]
        per_turn[arm].append({"turn": t, "tokens": u["totalTokens"], "ok": ok, "sec": row["elapsed_seconds"],
                              "tools": tools, "models": models,
                              "row_tokens": row["usage"]["totalTokens"], "row_passed": row["passed"]})
        assert row["usage"]["totalTokens"] == u["totalTokens"], (arm, t)
        assert row["passed"] == ok, (arm, t, ans, expected[t])
    s = summarize(tot)
    s["passed"] = passes
    s["reads"] = reads
    s["recall_turn_tools"] = recall_tools
    s["sum_elapsed"] = round(sum(p["sec"] for p in per_turn[arm]), 3)
    s["models"] = sorted({m for p in per_turn[arm] for m in map(tuple, p["models"])})
    out[arm] = s

a, b = ARMS
print(json.dumps(out, indent=1, default=list))
print("changes vs", a)
for k in ("totalTokens", "cost", "sum_elapsed", "uncached_in_plus_out", "input", "cacheRead", "peak_ctx", "mean_ctx"):
    print(k, out[a][k], out[b][k], pct(out[b][k], out[a][k]))
# paired per-turn time diffs
d = [q["sec"] - p["sec"] for p, q in zip(per_turn[a], per_turn[b])]
print("per-turn time diffs (b-a):", [round(x, 2) for x in d])
print("sign test p:", sign_test_p(d), "wilcoxon:", wilcoxon_signed_rank_exact(d))
print("turns where b slower:", sum(1 for x in d if x > 0), "of", len(d))
