"""Paired persistent OMP development pilot for old source-result elision."""
from contextlib import ExitStack
import dataclasses
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "oh-my-pi/python/omp-rpc/src"))
from omp_rpc import RpcClient  # noqa: E402
from evals.omp_multiturn_context_pair import TASKS, SYSTEM  # noqa: E402

BASE = ROOT / ".stratum/omp-context-elide-pilot"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-context-elide-pilot-protocol.json"
REPORT = ROOT / "docs/audits/2026-09-23-omp-context-elide-pilot-results.json"
ARMS = ["baseline", "elide"]
ORDER = [(i, arm) for i in range(len(TASKS)) for arm in (ARMS[i % 2:] + ARMS[:i % 2])]


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def main():
    definition = {
        "schema": 1, "kind": "context_source_result_elision_development",
        "model": "zai/glm-5.3-flash", "thinking": "low", "tasks": TASKS,
        "system": SYSTEM, "arms": ARMS, "order": ORDER,
        "tools": ["read", "grep"], "cwd": str(ROOT.parent),
        "elide_keep_recent": 4, "elide_checkpoint": 4,
        "extension_sha256": hashlib.sha256((ROOT / "integrations/omp-context-elide.ts").read_bytes()).hexdigest(),
        "grading": "Exact answer substrings and first user message present in each persistent session; all attempts retained.",
        "limits": "Repeated authored source questions; development only. Provider cache uncontrolled."
    }
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != definition:
        raise RuntimeError("Frozen protocol changed")
    save(PROTOCOL, definition)
    BASE.mkdir(parents=True, exist_ok=True)
    receipt = {"protocol": str(PROTOCOL.relative_to(ROOT)), "rows": []}
    with ExitStack() as stack:
        clients = {}
        for arm in ARMS:
            env = os.environ.copy()
            env["STRATUM_ELIDE_KEEP"] = "4"
            env["STRATUM_ELIDE_CHECKPOINT"] = "4"
            extra = ["--no-extensions", "--system-prompt", SYSTEM]
            if arm == "elide":
                extra += ["-e", str(ROOT / "integrations/omp-context-elide.ts")]
            clients[arm] = stack.enter_context(RpcClient(
                model="zai/glm-5.3-flash", thinking="low", no_session=True,
                no_skills=True, no_rules=True, no_title=True,
                tools=("read", "grep"), extra_args=extra,
                env=env, cwd=ROOT.parent, request_timeout=145))
        for i, arm in ORDER:
            print(json.dumps({"start": i + 1, "arm": arm}), flush=True)
            started = time.monotonic()
            turn = clients[arm].prompt_and_wait(TASKS[i]["prompt"], timeout=145)
            elapsed = round(time.monotonic() - started, 3)
            raw = BASE / f"{arm}-{i+1:02d}-{TASKS[i]['id']}.json"
            save(raw, [dataclasses.asdict(event) for event in turn.events])
            messages = [e.message for e in turn.events if e.type == "message_end" and e.message.get("role") == "assistant"]
            usage = {k: sum((m.get("usage") or {}).get(k, 0) for m in messages)
                     for k in ("input", "output", "cacheRead", "cacheWrite", "totalTokens")}
            usage["estimated_cost_usd"] = sum(((m.get("usage") or {}).get("cost") or {}).get("total", 0) for m in messages)
            history = clients[arm].get_messages()
            first_user = any(m.get("role") == "user" and any(c.get("type") == "text" and TASKS[0]["prompt"] in c.get("text", "")
                            for c in m.get("content", [])) for m in history)
            valid = bool(messages) and all(m.get("provider") == "zai" and m.get("model") == "glm-5.3-flash" for m in messages)
            answer = turn.assistant_text or ""
            row = {"turn": i + 1, "task": TASKS[i]["id"], "arm": arm,
                   "valid_model": valid, "first_user_present": first_user,
                   "success": valid and first_user and all(s in answer for s in TASKS[i]["must"]),
                   "answer": answer, "usage": usage, "provider_turns": len(messages),
                   "tool_calls": [e.tool_name for e in turn.events if e.type == "tool_execution_start"],
                   "elapsed_seconds": elapsed, "raw": str(raw.relative_to(ROOT))}
            receipt["rows"].append(row)
            save(REPORT, receipt)
            print(json.dumps({"end": i + 1, "arm": arm, "success": row["success"],
                              "tokens": usage["totalTokens"], "tools": row["tool_calls"],
                              "elapsed": elapsed}), flush=True)


if __name__ == "__main__":
    main()
