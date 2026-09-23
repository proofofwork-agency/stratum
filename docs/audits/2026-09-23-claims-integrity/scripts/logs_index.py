"""Index ~/.omp/logs OMP process logs of 2026-09-23 (pid, window, models, agent_end count, ctx tokens, compactions).
Used to cross-check that experiment windows contain no undisclosed extra attempts."""
import json
import sys
from pathlib import Path

rows = []
for p in sorted(Path.home().joinpath(".omp/logs").glob("omp.2026-09-2[23].*.log")):
    first = last = None
    models = set()
    ends = 0
    ctx = []
    cwds = set()
    comp = 0
    for line in p.open(errors="replace"):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        ts = e.get("timestamp")
        if ts:
            first = first or ts
            last = ts
        msg = e.get("message", "")
        if msg == "agent_end maintenance routing" and e.get("route") == "entered":
            ends += 1
            models.add(f'{e.get("provider")}/{e.get("model")}')
        if msg == "Auto-compaction threshold decision":
            ctx.append(e.get("assistantUsageContextTokens"))
            if e.get("shouldCompact"):
                comp += 1
        for k in ("cwd", "workingDirectory"):
            if e.get(k):
                cwds.add(e[k])
    rows.append({"pid": p.name.split(".")[2], "first": first, "last": last, "models": sorted(models),
                 "agent_ends": ends, "max_ctx": max([c for c in ctx if c] or [0]), "compactions": comp,
                 "bytes": p.stat().st_size})
json.dump(rows, open(Path(__file__).parent / "logs_index.json", "w"), indent=0)
lo, hi = (sys.argv[1], sys.argv[2]) if len(sys.argv) > 2 else ("", "~")
for r in rows:
    if r["first"] and lo <= r["first"] <= hi:
        print(r["first"][11:19], r["last"][11:19] if r["last"] else "", r["pid"], r["models"], "ends", r["agent_ends"], "maxctx", r["max_ctx"], "comp", r["compactions"], r["bytes"])
