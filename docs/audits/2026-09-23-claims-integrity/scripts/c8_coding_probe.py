"""Claim 8: recompute result-virtualize coding probe from raw events; check edit args vs expected."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from omplib import *  # noqa

ROOT = Path("/Users/danillofelanso/projects/proofofworks/ds/stratum")
AREA = ROOT / ".stratum/omp-result-virtualize-coding-probe"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def task(index):
    name = f'module-{index:02}.ts'
    old, new = ([('export const FEATURE_GATE = false;', 'export const FEATURE_GATE = true;'),
                 ('export function budget(n: number) { return n * 3; }', 'export function budget(n: number) { return n * 4; }')][index - 1])
    lines = [f'// filler {i:03}: stable source context for routing, reference, validation, and imports.' for i in range(1, 301)]
    lines[190 if index == 1 else 257] = old
    source = '\n'.join(lines) + '\n'
    expected = source.replace(old, new)
    return name, old, new, source, expected


proto = json.loads((ROOT / "docs/audits/2026-09-23-omp-result-virtualize-coding-probe-protocol.json").read_text())
for i, t in enumerate(proto["tasks"]):
    name, old, new, source, expected = task(i + 1)
    assert sha(source.encode()) == t["source_sha256"], "source hash mismatch"
    assert sha(expected.encode()) == t["expected_sha256"], "expected hash mismatch"
print("fixture regeneration matches protocol hashes: OK")

out = {}
for arm in ("ordinary", "virtualized"):
    tot = empty()
    secs = 0
    for n in (1, 2):
        ev = json.loads((AREA / arm / f"turn-{n}.json").read_text())["events"]
        msgs = assistant_messages_from_events(ev)
        u = usage_of(msgs)
        tot = merge(tot, u)
        edits = [e for e in ev if e.get("type") == "tool_execution_start" and e.get("tool_name") == "edit"]
        reads = [e for e in ev if e.get("type") == "tool_execution_end" and e.get("tool_name") == "read"]
        rlen = [sum(len(b.get("text", "")) for b in e["result"].get("content", []) if b.get("type") == "text") for e in reads]
        print(arm, n, "tokens", u["totalTokens"], "calls", u["calls"], "ctx", u["ctx"], "read chars", rlen)
        for e in edits:
            print("   edit args:", json.dumps(e.get("args"))[:400])
        ends = [e for e in ev if e.get("type") == "tool_execution_end" and e.get("tool_name") == "edit"]
        for e in ends:
            print("   edit result:", json.dumps(e.get("result"))[:300], "isError", e.get("is_error"))
    out[arm] = summarize(tot)
print(json.dumps(out, indent=1))
a, b = out["ordinary"], out["virtualized"]
for k in ("totalTokens", "cost", "uncached_in_plus_out", "input", "cacheRead", "peak_ctx", "mean_ctx"):
    print(k, a[k], b[k], pct(b[k], a[k]))
res = json.loads((ROOT / "docs/audits/2026-09-23-omp-result-virtualize-coding-probe-results.json").read_text())
sa = sum(r["elapsed_seconds"] for r in res["rows"] if r["arm"] == "ordinary")
sb = sum(r["elapsed_seconds"] for r in res["rows"] if r["arm"] == "virtualized")
print("time", sa, sb, pct(sb, sa))
