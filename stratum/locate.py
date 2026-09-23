"""Bounded literal lookup in one indexed, unchanged local source file."""

from __future__ import annotations

import ast
from pathlib import Path, PurePosixPath
import re
import subprocess

from .core import StratumError, digest, words
from .store import Store


def locate(store: Store, scope: str, path: str, literal: str, *, budget: int = 4000,
           context: int = 2, limit: int = 5) -> dict:
    if not scope or not isinstance(path, str) or not path or not isinstance(literal, str) or not literal:
        raise StratumError("Scope, indexed path and nonempty literal are required")
    parsed = PurePosixPath(path)
    if parsed.is_absolute() or path != parsed.as_posix() or any(p in {".", ".."} for p in parsed.parts):
        raise StratumError("Path must be relative to the indexed scope")
    if len(literal) > 1000 or not 1 <= budget <= 100000 or not 0 <= context <= 10 or not 1 <= limit <= 20:
        raise StratumError("Invalid locate limits")
    row = store.db.execute("SELECT s.hash,sc.root FROM sources s JOIN scopes sc ON sc.name=s.scope "
                           "WHERE s.scope=? AND s.uri=? AND s.kind='file'", (scope, path)).fetchone()
    if row is None:
        raise StratumError("Path is not an indexed local file in the selected scope")
    root = Path(row["root"])
    source = root.joinpath(*parsed.parts)
    if source.is_symlink() or not source.resolve().is_relative_to(root.resolve()):
        raise StratumError("Indexed source path is no longer safe")
    try:
        body = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise StratumError("Indexed source is unreadable") from exc
    if digest(body) != row["hash"]:
        raise StratumError("Indexed source changed; reindex before locating")
    lines = body.splitlines()
    matches = [i for i, line in enumerate(lines) if literal in line]
    def priority(i: int) -> tuple[int, int]:
        line = lines[i].strip()
        if re.search(r'\btype\s*:\s*["\'`]', line) or re.search(r'\bon\s*\(\s*event\s*:', line):
            return (0, i)
        if re.search(r'\b(?:const|let|var|function|class|def|interface|enum)\b', line):
            return (1, i)
        if line.startswith(("//", "/*", "*", "#", "import ", "export type {")):
            return (3, i)
        return (2, i)
    ranked = sorted(matches, key=priority)
    evidence = []
    used = 0
    for i in ranked[:limit]:
        lo, hi = max(0, i-context), min(len(lines), i+context+1)
        excerpt = "\n".join(f"{j+1}: {lines[j]}" for j in range(lo, hi))
        cost = len(excerpt.encode("utf-8"))
        if used + cost > budget:
            break
        evidence.append({"lines": [lo+1, hi], "match_line": i+1, "text": excerpt})
        used += cost
    return {"scope": scope, "path": path, "version": row["hash"],
            "freshness": "verified_local_bytes", "literal": literal,
            "matches": len(matches), "evidence": evidence,
            "truncated": len(evidence) < len(matches), "coverage": "exact literal in this indexed file only"}


def prefetch(store: Store, scope: str, path: str, query: str, *, budget: int = 2400,
             limit: int = 3) -> dict:
    """Select small source spans before a model turn when its prompt names one file."""
    if not isinstance(query, str) or not query.strip() or len(query) > 16000:
        raise StratumError("Prefetch needs a bounded nonempty query")
    if not 100 <= budget <= 100000 or not 1 <= limit <= 8:
        raise StratumError("Invalid prefetch limits")
    # Reuse the exact lookup's path, scope, and freshness checks. A sentinel
    # literal can never appear, so this does not send unrelated source text.
    checked = locate(store, scope, path, "\0", budget=1, context=0, limit=1)
    row = store.db.execute("SELECT root FROM scopes WHERE name=?", (scope,)).fetchone()
    body = (Path(row["root"]) / path).read_text(encoding="utf-8")
    if digest(body) != checked["version"]:
        raise StratumError("Indexed source changed during prefetch")
    lines = body.splitlines()
    prompt_terms = set(words(query.replace("_", " "))) - set(words(path.replace("_", " ")))
    prompt_terms -= {"reply", "only", "exact", "source", "file", "what", "which", "line", "string", "call", "expression"}
    if prompt_terms & {"hash", "hashes", "hashed", "digest"}:
        prompt_terms.add("sha256")
    scored = []
    for i, line in enumerate(lines):
        normalized = set(words(line.replace("_", " ")))
        overlap = prompt_terms & normalized
        if not overlap:
            continue
        stripped = line.strip()
        declaration = bool(re.search(r'\b(?:const|let|var|def|function|class|type|interface|return)\b', stripped))
        comment = stripped.startswith(("//", "/*", "*", "#"))
        score = len(overlap) * 10 + (5 if declaration else 0) - (8 if comment else 0)
        scored.append((score, i))
    scored.sort(key=lambda item: (-item[0], item[1]))
    evidence, selected, used = [], set(), 0
    for score, i in scored:
        if len(evidence) >= limit:
            break
        lo, hi = max(0, i-6), min(len(lines), i+7)
        if any(j in selected for j in range(lo, hi)):
            continue
        excerpt = "\n".join(f"{j+1}: {lines[j]}" for j in range(lo, hi))
        cost = len(excerpt.encode("utf-8"))
        if used + cost > budget:
            continue
        evidence.append({"lines": [lo+1, hi], "focus_line": i+1, "score": score, "text": excerpt})
        selected.update(range(lo, hi))
        used += cost
    return {"scope": scope, "path": path, "version": checked["version"],
            "freshness": "verified_local_bytes", "evidence": evidence,
            "coverage": "ranked excerpts from this indexed file; verify missing details with tools"}


def discover(store: Store, scope: str, query: str, *, limit: int = 3) -> dict:
    """Find fresh source declarations for a distinctive identifier in a scope."""
    if not isinstance(query, str) or not query.strip() or len(query) > 16000 or not 1 <= limit <= 8:
        raise StratumError("Discover needs a bounded query and limit")
    row = store.db.execute("SELECT root FROM scopes WHERE name=?", (scope,)).fetchone()
    if row is None:
        raise StratumError("Unknown indexed scope")
    identifiers = re.findall(r"\b[A-Za-z_][A-Za-z_0-9]*\b", query)
    anchors = [s for s in identifiers if "_" in s or re.search(r"[a-z][A-Z]", s)]
    if not anchors:
        return {"scope": scope, "symbol": None, "evidence": [], "coverage": "no distinctive identifier"}
    symbol = max(anchors, key=len)
    root = Path(row["root"])
    try:
        proc = subprocess.run(["rg", "-l", "-F", "--", symbol, "."], cwd=root,
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StratumError("Local identifier search failed") from exc
    if proc.returncode not in {0, 1}:
        raise StratumError("Local identifier search failed")
    candidates = []
    for raw in proc.stdout.splitlines()[:200]:
        path = raw.removeprefix("./")
        indexed = store.db.execute("SELECT hash FROM sources WHERE scope=? AND uri=? AND kind='file'",
                                   (scope, path)).fetchone()
        if indexed is None:
            continue
        source = root / path
        if source.is_symlink() or not source.resolve().is_relative_to(root.resolve()):
            continue
        try:
            body = source.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if digest(body) != indexed["hash"]:
            continue
        for i, line in enumerate(body.splitlines(), 1):
            if symbol not in line:
                continue
            declaration = bool(re.search(r"\b(?:const|let|var|function|def|class|type|interface)\s+" + re.escape(symbol) + r"\b", line))
            if not declaration:
                continue
            score = 100 + (15 if "/src/" in f"/{path}" else 0) - (30 if "/test" in f"/{path}" or path.startswith("docs/") else 0)
            candidates.append((score, path, i, line.strip(), indexed["hash"]))
    candidates.sort(key=lambda r: (-r[0], r[1], r[2]))
    evidence = [{"path": path, "line": line, "text": text, "version": version,
                 "freshness": "verified_local_bytes"} for _, path, line, text, version in candidates[:limit]]
    return {"scope": scope, "symbol": symbol, "evidence": evidence,
            "coverage": "indexed local declarations matching this exact identifier only"}


def bundle(store: Store, scope: str, path: str, *, budget: int = 3500) -> dict:
    """Read one indexed source and its direct local imports under one byte cap."""
    if not 100 <= budget <= 100000:
        raise StratumError("Invalid bundle budget")
    checked = locate(store, scope, path, "\0", budget=1, context=0, limit=1)
    root_row = store.db.execute("SELECT root FROM scopes WHERE name=?", (scope,)).fetchone()
    root = Path(root_row["root"])
    entry = root / path
    body = entry.read_text(encoding="utf-8")
    if digest(body) != checked["version"]:
        raise StratumError("Indexed source changed during bundle")
    parent = PurePosixPath(path).parent
    available = {r["uri"] for r in store.db.execute("SELECT uri FROM sources WHERE scope=? AND kind='file'", (scope,))}
    dependencies = []
    if path.endswith(".py"):
        try:
            tree = ast.parse(body)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    dependencies.extend(alias.name.split(".")[0] + ".py" for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    dependencies.append(node.module.split(".")[0] + ".py")
        except (SyntaxError, ValueError):
            pass
    elif path.endswith((".ts", ".tsx", ".js", ".jsx")):
        dependencies.extend(re.findall(r"\bfrom\s+[\"']\./([^\"']+)[\"']", body))
    selected = [path]
    for dep in dependencies:
        candidate = (parent / dep).as_posix()
        if candidate in available and candidate not in selected:
            selected.append(candidate)
    evidence, used = [], 0
    for name in selected[:8]:
        row = store.db.execute("SELECT hash FROM sources WHERE scope=? AND uri=? AND kind='file'", (scope, name)).fetchone()
        if row is None:
            continue
        source = root / name
        if source.is_symlink() or not source.resolve().is_relative_to(root.resolve()):
            continue
        try:
            text = source.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if digest(text) != row["hash"]:
            raise StratumError("Indexed source changed during bundle")
        numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(text.splitlines(), 1))
        size = len(numbered.encode("utf-8"))
        if used + size > budget:
            continue
        evidence.append({"path": name, "version": row["hash"], "lines": [1, len(text.splitlines())],
                         "text": numbered, "freshness": "verified_local_bytes"})
        used += size
    neighbors = sorted(name for name in available if PurePosixPath(name).parent == parent)[:20]
    return {"scope": scope, "entry": path, "evidence": evidence,
            "neighbors": neighbors, "truncated": len(evidence) < len(selected),
            "coverage": "entry and direct local imports only; indexed fresh bytes"}
