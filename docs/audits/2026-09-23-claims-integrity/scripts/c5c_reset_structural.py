"""Claim 5c: recompute OMP persistent vs reset structural pair from raw turn files; re-grade temp repos."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from omplib import *  # noqa

ROOT = Path("/Users/danillofelanso/projects/proofofworks/ds/stratum")
AREA = ROOT / ".stratum/omp-turn-reset-structural"
proto = json.loads((ROOT / "docs/audits/2026-09-23-omp-turn-reset-structural-protocol.json").read_text())
res = json.loads((ROOT / "docs/audits/2026-09-23-omp-turn-reset-structural-results.json").read_text())
out = {}
for arm in ("persistent", "reset"):
    tot = empty()
    per = []
    for t in range(1, 9):
        ev = json.loads((AREA / arm / f"turn-{t:02}.json").read_text())["events"]
        u = usage_of(assistant_messages_from_events(ev))
        tot = merge(tot, u)
        per.append(u["totalTokens"])
    s = summarize(tot)
    rows = [r for r in res["rows"] if r["arm"] == arm]
    s["per_turn_tokens"] = per
    s["row_tokens"] = sum(r["usage"]["totalTokens"] for r in rows)
    s["passed"] = [r["passed"] for r in rows]
    s["sum_elapsed"] = round(sum(r["elapsed_seconds"] for r in rows), 3)
    s["elapsed"] = [r["elapsed_seconds"] for r in rows]
    out[arm] = s
print(json.dumps(out, indent=1, default=list))
a, b = out["persistent"], out["reset"]
for k in ("totalTokens", "cost", "sum_elapsed", "uncached_in_plus_out", "peak_ctx", "mean_ctx", "calls"):
    print(k, a[k], b[k], pct(b[k], a[k]))
repos = json.loads((AREA / "repos.json").read_text())
exp = {t["file"]: t["expected_sha256"] for t in proto["tasks"]}
for arm, p in repos.items():
    p = Path(p)
    if p.exists():
        got = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in p.iterdir() if f.is_file()}
        print("REGRADE", arm, sum(got.get(k) == v for k, v in exp.items()), "/", len(exp),
              [k for k, v in exp.items() if got.get(k) != v])
    else:
        print("REGRADE", arm, "repo gone")
