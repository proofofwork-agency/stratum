"""Context-window fill per provider call in historical NON-steelseed project sessions (steelseed skipped unopened),
versus benchmark peak fills. Prompt size per call = input + cacheRead + cacheWrite."""
import json
from pathlib import Path
from statistics import median

PROJ = str(Path.home() / "projects/proofofworks")
ctx = []
per_session_peak = []
models = {}
for p in sorted((Path.home() / ".omp/agent/sessions").rglob("*.jsonl")):
    if "steelseed" in str(p).lower():
        continue
    cwd = ""
    vals = []
    try:
        for line in p.open():
            e = json.loads(line)
            if e.get("type") == "session":
                cwd = e.get("cwd") or ""
            if e.get("type") == "message" and (e.get("message") or {}).get("role") == "assistant":
                m = e["message"]
                u = m.get("usage") or {}
                v = (u.get("input", 0) or 0) + (u.get("cacheRead", 0) or 0) + (u.get("cacheWrite", 0) or 0)
                vals.append(v)
                models[m.get("model")] = models.get(m.get("model"), 0) + 1
    except (OSError, ValueError, TypeError):
        continue
    c = Path(cwd)
    if not cwd or "/.stratum/" in cwd or c.name.startswith("stratum-omp-adapter-") or cwd.startswith("/tmp/") \
            or c.name.startswith("sdk-general-agent-pilot") or not cwd.startswith(PROJ + "/"):
        continue
    if vals:
        ctx.extend(vals)
        per_session_peak.append(max(vals))
ctx.sort()
q = lambda a, f: a[min(len(a) - 1, int(f * (len(a) - 1)))]
print("provider calls", len(ctx), "mean ctx", round(sum(ctx) / len(ctx)), "median", median(ctx),
      "p10", q(ctx, .1), "p90", q(ctx, .9), "p99", q(ctx, .99), "max", ctx[-1])
per_session_peak.sort()
print("sessions", len(per_session_peak), "median session peak", median(per_session_peak), "p90 session peak", q(per_session_peak, .9))
print("share of calls with ctx > 100k:", round(sum(v > 100_000 for v in ctx) / len(ctx), 3), " > 57k:", round(sum(v > 57_000 for v in ctx) / len(ctx), 3))
print("models (calls):", sorted(models.items(), key=lambda kv: -kv[1])[:8])
