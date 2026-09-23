"""Claim 4: independent re-implementation of the OMP session / turn-profile census.
HARD RULE: any session path containing 'steelseed' is skipped BEFORE opening (user constraint).
So this recomputes only the non-steelseed part and compares with the audited aggregates."""
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

SESS = Path.home() / ".omp/agent/sessions"
PROJ = str(Path.home() / "projects/proofofworks")
SOURCE_TOOLS = {'read', 'grep', 'glob', 'find', 'ls'}
COMMAND_TOOLS = {'bash', 'edit', 'write', 'patch', 'apply_patch'}
CUTOFFS = {"session_census": datetime(2026, 9, 23, 2, 26, 38, tzinfo=timezone.utc).timestamp(),
           "turn_profile": datetime(2026, 9, 23, 7, 37, 47, tzinfo=timezone.utc).timestamp()}

paths_all = sorted(SESS.rglob("*.jsonl"))
skipped = [p for p in paths_all if "steelseed" in str(p).lower()]
paths = [p for p in paths_all if "steelseed" not in str(p).lower()]


def category(cwd):
    c = Path(cwd)
    if "/.stratum/" in str(c) or c.name.startswith("stratum-omp-adapter-"):
        return "stratum_evaluation"
    if str(c).startswith("/tmp/") or c.name.startswith("sdk-general-agent-pilot"):
        return "temporary"
    if not str(c).startswith(PROJ + "/"):
        return "outside_project_root"
    return "project"


def parse(p):
    cwd = ""
    turns = []
    cur = None
    tot = Counter()
    try:
        with p.open() as s:
            for line in s:
                e = json.loads(line)
                if e.get("type") == "session":
                    cwd = e.get("cwd") or ""
                if e.get("type") != "message":
                    continue
                m = e.get("message") or {}
                r = m.get("role")
                if r == "user":
                    cur = {"tokens": Counter(), "tools": Counter(), "pt": 0}
                    turns.append(cur)
                    tot["user_turns"] += 1
                elif r == "assistant":
                    u = m.get("usage") or {}
                    tot["provider_turns"] += 1
                    for k in ("input", "output", "cacheRead", "cacheWrite", "totalTokens"):
                        tot[k] += u.get(k, 0) or 0
                    tot["cost"] += ((u.get("cost") or {}).get("total", 0) or 0)
                    if cur is not None:
                        cur["pt"] += 1
                        for k in ("input", "output", "cacheRead", "cacheWrite", "totalTokens"):
                            cur["tokens"][k] += u.get(k, 0) or 0
                        for b in m.get("content") or []:
                            if isinstance(b, dict) and b.get("type") == "toolCall":
                                cur["tools"][b.get("name") or "unknown"] += 1
    except (OSError, ValueError, TypeError):
        return None
    return {"cwd": cwd, "turns": turns, "tot": tot, "mtime": p.stat().st_mtime}


def classify(t):
    tools = set(t["tools"])
    if tools & COMMAND_TOOLS:
        return 'command_or_edit'
    if not tools:
        return 'tool_free'
    if tools <= SOURCE_TOOLS:
        return 'source_only'
    return 'other_tools'


recs = [r for r in (parse(p) for p in paths) if r is not None and r["cwd"] and r["tot"]["provider_turns"]]
out = {"files_total": len(paths_all), "files_skipped_steelseed_unopened": len(skipped), "files_parsed": len(paths)}
for label, cut in [("all_now", None), ("<=session_census_time", CUTOFFS["session_census"]), ("<=turn_profile_time", CUTOFFS["turn_profile"])]:
    proj = [r for r in recs if category(r["cwd"]) == "project" and (cut is None or r["mtime"] <= cut)]
    tot = Counter()
    for r in proj:
        tot.update(r["tot"])
    ranked = sorted((r["tot"]["totalTokens"] for r in proj), reverse=True)
    lanes = defaultdict(Counter)
    for r in proj:
        for t in r["turns"]:
            if not t["pt"]:
                continue
            lanes[classify(t)]["logical"] += t["tokens"]["totalTokens"]
            lanes[classify(t)]["user_turns"] += 1
            lanes[classify(t)]["provider_turns"] += t["pt"]
    attributed = sum(v["logical"] for v in lanes.values())
    by_proj = Counter()
    for r in proj:
        by_proj[Path(r["cwd"]).name] += r["tot"]["totalTokens"]
    out[label] = {
        "project_sessions": len(proj), "user_turns": tot["user_turns"], "provider_turns": tot["provider_turns"],
        "logical_tokens": tot["totalTokens"], "cacheRead_share": round(tot["cacheRead"] / tot["totalTokens"], 4) if tot["totalTokens"] else None,
        "cost": round(tot["cost"], 2),
        "top10_share": round(sum(ranked[:10]) / sum(ranked), 4) if ranked else None,
        "lane_share": {k: round(v["logical"] / attributed, 4) for k, v in lanes.items()},
        "lane_user_turns": {k: v["user_turns"] for k, v in lanes.items()},
        "median_provider_turns_per_user_turn_cmd": None,
        "top_projects": by_proj.most_common(8),
    }
print(json.dumps(out, indent=1))

# Arithmetic cross-check against audited aggregates: audited project totals minus audited steelseed row
aud = json.load(open("/Users/danillofelanso/projects/proofofworks/ds/stratum/docs/audits/2026-09-23-omp-local-session-census.json"))
g = aud["groups"]["project"]
ss = g["projects"].get("steelseed", {})
print("audited project totals:", g["totals"]["sessions"], g["totals"]["user_turns"], g["totals"]["totalTokens"])
print("audited steelseed row:", ss, "share", round(ss.get("totalTokens", 0) / g["totals"]["totalTokens"], 4))
print("implied non-steelseed:", g["totals"]["sessions"] - ss.get("sessions", 0), g["totals"]["user_turns"] - ss.get("user_turns", 0),
      g["totals"]["totalTokens"] - ss.get("totalTokens", 0))
