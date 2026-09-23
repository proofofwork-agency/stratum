"""Claim 3b: exact-edit prompt syntax census on NON-steelseed sessions (steelseed paths skipped unopened).
Regexes copied verbatim from stratum/exact_edits.py (no import => no pycache writes)."""
import json
import re
from collections import Counter
from pathlib import Path

_PAIR = re.compile(
    r"^[ \t]*Replace this(?:[^\n:]*)?:[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*```[^\r\n]*\r?\n(?P<old>.*?)\r?\n```[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*[ \t]*with:[ \t]*\r?\n"
    r"(?:[ \t]*\r?\n)*"
    r"```[^\r\n]*\r?\n(?P<new>.*?)\r?\n```",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)
_CLAIM = re.compile(r"^[ \t]*Replace this\b", re.IGNORECASE | re.MULTILINE)
_COMPLETE = re.compile(r"\b(?:make exactly (?:this|these) changes?|do not modify anything else)\b", re.IGNORECASE)
PROJ = str(Path.home() / "projects/proofofworks")


def exact_syntax(text):
    if len(text) > 64_000 or not _COMPLETE.search(text):
        return False
    pairs = list(_PAIR.finditer(text))
    return 1 <= len(pairs) <= 20 and len(_CLAIM.findall(text)) == len(pairs)


def category(cwd):
    c = Path(cwd)
    if "/.stratum/" in str(cwd) or c.name.startswith("stratum-omp-adapter-"):
        return "stratum_evaluation"
    if str(c).startswith("/tmp/") or c.name.startswith("sdk-general-agent-pilot"):
        return "temporary"
    if not str(c).startswith(PROJ + "/"):
        return "outside_project_root"
    return "project"


cnt = Counter()
evalcnt = Counter()
for p in sorted((Path.home() / ".omp/agent/sessions").rglob("*.jsonl")):
    if "steelseed" in str(p).lower():
        continue
    cwd = ""
    users = 0
    exact = 0
    pt = 0
    try:
        for line in p.open():
            e = json.loads(line)
            if e.get("type") == "session":
                cwd = e.get("cwd") or ""
            if e.get("type") != "message":
                continue
            m = e.get("message") or {}
            if m.get("role") == "user":
                text = "\n".join(b.get("text", "") for b in (m.get("content") or []) if isinstance(b, dict) and b.get("type") == "text")
                users += 1
                exact += exact_syntax(text)
            elif m.get("role") == "assistant":
                pt += 1
    except (OSError, ValueError, TypeError):
        continue
    if not cwd or not pt:
        continue
    cat = category(cwd)
    target = cnt if cat == "project" else evalcnt
    target[cat + "_sessions"] += 1
    target["user_turns"] += users
    target["exact_turns"] += exact
print("non-steelseed project:", dict(cnt))
print("other categories (sanity: eval sessions should contain benchmark prompts):", dict(evalcnt))
