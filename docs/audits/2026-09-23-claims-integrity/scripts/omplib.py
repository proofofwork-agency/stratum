"""Read-only helpers to recompute OMP usage from raw event files (agentB audit)."""
from __future__ import annotations

import json
import math
from pathlib import Path

KEYS = ("input", "output", "cacheRead", "cacheWrite", "totalTokens")


def assistant_messages_from_events(events):
    """Assistant messages from message_end events (the unit the eval scripts sum)."""
    out = []
    for e in events:
        if e.get("type") == "message_end":
            m = e.get("message") or {}
            if m.get("role") == "assistant":
                out.append(m)
    return out


def usage_of(messages):
    r = {k: 0 for k in KEYS}
    r["cost"] = 0.0
    r["calls"] = 0
    r["ctx"] = []  # per-call prompt size = input + cacheRead + cacheWrite
    r["total_mismatch"] = 0
    r["reasoning_fields"] = set()
    for m in messages:
        u = m.get("usage") or {}
        for k in KEYS:
            r[k] += u.get(k, 0) or 0
        if (u.get("input", 0) + u.get("output", 0) + u.get("cacheRead", 0) + u.get("cacheWrite", 0)) != u.get("totalTokens", 0):
            r["total_mismatch"] += 1
        for k in u:
            if k not in KEYS and k != "cost":
                r["reasoning_fields"].add(k)
        r["cost"] += ((u.get("cost") or {}).get("total", 0)) or 0
        r["calls"] += 1
        r["ctx"].append((u.get("input", 0) or 0) + (u.get("cacheRead", 0) or 0) + (u.get("cacheWrite", 0) or 0))
    return r


def merge(a, b):
    out = {k: a[k] + b[k] for k in KEYS}
    out["cost"] = a["cost"] + b["cost"]
    out["calls"] = a["calls"] + b["calls"]
    out["ctx"] = a["ctx"] + b["ctx"]
    out["total_mismatch"] = a["total_mismatch"] + b["total_mismatch"]
    out["reasoning_fields"] = a["reasoning_fields"] | b["reasoning_fields"]
    return out


def empty():
    r = {k: 0 for k in KEYS}
    r.update(cost=0.0, calls=0, ctx=[], total_mismatch=0, reasoning_fields=set())
    return r


def pct(new, old):
    return round(100.0 * (new - old) / old, 2) if old else float("nan")


def summarize(u):
    ctx = u["ctx"]
    return {
        **{k: u[k] for k in KEYS},
        "uncached_in_plus_out": u["input"] + u["output"] + u["cacheWrite"],
        "cost": round(u["cost"], 6),
        "calls": u["calls"],
        "peak_ctx": max(ctx) if ctx else 0,
        "mean_ctx": round(sum(ctx) / len(ctx), 1) if ctx else 0,
        "total_mismatch": u["total_mismatch"],
        "extra_usage_fields": sorted(u["reasoning_fields"]),
    }


def sign_test_p(diffs):
    """Two-sided exact sign test p-value for paired differences (ignores zeros)."""
    pos = sum(1 for d in diffs if d > 0)
    neg = sum(1 for d in diffs if d < 0)
    n = pos + neg
    if n == 0:
        return 1.0
    k = min(pos, neg)
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def wilcoxon_signed_rank_exact(diffs):
    """Exact two-sided Wilcoxon signed-rank p (small n, no ties handling beyond average ranks)."""
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n == 0:
        return 1.0, 0
    absd = sorted((abs(x), i) for i, x in enumerate(d))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and absd[j + 1][0] == absd[i][0]:
            j += 1
        r = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[absd[k][1]] = r
        i = j + 1
    wplus = sum(r for r, x in zip(ranks, d) if x > 0)
    # exact distribution by enumeration over signs (n <= 22 ok)
    if n > 22:
        return float("nan"), wplus
    from itertools import product
    total = 0
    count = 0
    obs = min(wplus, sum(ranks) - wplus)
    # DP over sums with doubled ranks to keep ints
    rk = [int(round(2 * r)) for r in ranks]
    dist = {0: 1}
    for r in rk:
        nd = {}
        for s, c in dist.items():
            nd[s] = nd.get(s, 0) + c
            nd[s + r] = nd.get(s + r, 0) + c
        dist = nd
    tot = 2 ** n
    o2 = int(round(2 * obs))
    p = sum(c for s, c in dist.items() if s <= o2) / tot
    return min(1.0, 2 * p), wplus


def load_json(p):
    return json.loads(Path(p).read_text())
