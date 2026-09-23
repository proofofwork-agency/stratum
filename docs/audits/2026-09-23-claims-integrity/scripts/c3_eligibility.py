"""Claim 3: which benchmark fixtures are eligible for the exact-edit compiler, and does the
compiled candidate equal the expected bytes? (Re-implementation of stratum/exact_edits.py; no import.)
Also: which eligible fixtures were already used in audits before the v19 run (08:47 local)."""
import json
import os
import re
import tarfile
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


def compile_exact(objective, source):
    if len(objective) > 64_000 or not _COMPLETE.search(objective):
        return None
    pairs = list(_PAIR.finditer(objective))
    if not pairs or len(pairs) > 20 or len(_CLAIM.findall(objective)) != len(pairs):
        return None
    spans = []
    for pair in pairs:
        old, new = pair.group("old"), pair.group("new")
        if not old or old == new or len(old) > 12_000 or len(new) > 12_000:
            return None
        if source.count(old) != 1:
            return None
        s = source.index(old)
        spans.append((s, s + len(old), new))
    spans.sort()
    if any(a[1] > b[0] for a, b in zip(spans, spans[1:])):
        return None
    out, cur = [], 0
    for s, e, new in spans:
        out += [source[cur:s], new]
        cur = e
    out.append(source[cur:])
    c = "".join(out)
    return c if c != source else None


ROOT = Path("/Users/danillofelanso/projects/proofofworks/ds")
ar = tarfile.open(ROOT / "oh-my-pi/packages/typescript-edit-benchmark/fixtures.tar.gz", "r:gz")
files = {}
for m in ar.getmembers():
    if m.isfile() and m.name.startswith("fixtures/"):
        files[m.name] = ar.extractfile(m).read()
ids = sorted({n.split("/")[1] for n in files})
eligible, correct = [], []
syntax_only = []
for i in ids:
    pre = f"fixtures/{i}/"
    prompt = files.get(pre + "prompt.md", b"").decode()
    inputs = {n[len(pre + "input/"):]: d for n, d in files.items() if n.startswith(pre + "input/")}
    exp = {n[len(pre + "expected/"):]: d for n, d in files.items() if n.startswith(pre + "expected/")}
    if _COMPLETE.search(prompt) and _PAIR.search(prompt):
        syntax_only.append(i)
    if len(inputs) != 1:
        continue
    name = next(iter(inputs))
    try:
        cand = compile_exact(prompt, inputs[name].decode())
    except UnicodeDecodeError:
        cand = None
    if cand is not None:
        eligible.append(i)
        if cand.encode() == exp.get(name):
            correct.append(i)

# fixture IDs used in audits written before v19 run
AUD = ROOT / "stratum/docs/audits"
cut = None
v19p = AUD / "2026-09-23-omp-v19-persistent-exact-protocol.json"
cut = v19p.stat().st_mtime
used_before = set()
for f in AUD.glob("*.json"):
    if f.stat().st_mtime < cut - 1:
        t = f.read_text(errors="replace")
        for i in ids:
            if f'"{i}"' in t or f"/{i}/" in t or f"{i}-" in t:
                used_before.add(i)
v19 = json.loads(v19p.read_text())["task_ids"]
print("fixtures:", len(ids), "syntax-matching prompts:", len(syntax_only), "compiler-eligible:", len(eligible), "compiled==expected:", len(correct))
print("eligible:", eligible)
print("eligible & not used before v19:", sorted(set(eligible) - used_before))
print("v19 selected:", sorted(v19))
print("selected == all eligible unused:", sorted(v19) == sorted(set(eligible) - used_before))
print("eligible but compiled != expected:", sorted(set(eligible) - set(correct)))
