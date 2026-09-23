"""Claim 9: recompute Astra V2 (and V3) five-pair from raw jsonl."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from omplib import *  # noqa

ROOT = Path("/Users/danillofelanso/projects/proofofworks/ds/stratum")
ver = sys.argv[1] if len(sys.argv) > 1 else "v2"
res = json.loads((ROOT / f"docs/audits/2026-09-23-omp-astra-pair-{ver}-results.json").read_text())
proto = json.loads((ROOT / f"docs/audits/2026-09-23-omp-astra-pair-{ver}-protocol.json").read_text())
arms = {}
for r in res["rows"]:
    ev = []
    for line in (ROOT / r["raw"]).read_text().splitlines():
        try:
            ev.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    msgs = assistant_messages_from_events(ev)
    u = usage_of(msgs)
    models = sorted({(m.get("provider"), m.get("model")) for m in msgs})
    assert u["totalTokens"] == r["usage"]["totalTokens"], (r["task"], r["arm"], u["totalTokens"], r["usage"]["totalTokens"])
    a = arms.setdefault(r["arm"], {"u": empty(), "ok": 0, "sec": 0.0, "tools": 0, "models": set(), "per": {}})
    a["u"] = merge(a["u"], u)
    a["ok"] += bool(r["success"])
    a["sec"] += r["elapsed_seconds"]
    a["tools"] += len(r["tools"])
    a["models"] |= set(models)
    a["per"][r["task"]] = (u["totalTokens"], r["elapsed_seconds"], r["success"])
for k, a in arms.items():
    s = summarize(a["u"])
    print(k, "ok", a["ok"], "sec", round(a["sec"], 3), "tools", a["tools"], "models", a["models"], json.dumps(s))
off, on = arms["off"], arms["on"]
so, sn = summarize(off["u"]), summarize(on["u"])
for k in ("totalTokens", "cost", "uncached_in_plus_out", "cacheRead", "peak_ctx", "calls"):
    print(k, so[k], sn[k], pct(sn[k], so[k]))
print("time", round(off["sec"], 3), round(on["sec"], 3), pct(on["sec"], off["sec"]))
tasks = sorted(off["per"])
dt = [on["per"][t][1] - off["per"][t][1] for t in tasks]
dk = [on["per"][t][0] - off["per"][t][0] for t in tasks]
print("per task (tokens off,on | sec off,on):")
for t in tasks:
    print("  ", t, off["per"][t][0], on["per"][t][0], "|", off["per"][t][1], on["per"][t][1])
print("time sign p", sign_test_p(dt), "tokens sign p", sign_test_p(dk))
print("order:", proto.get("order"))
