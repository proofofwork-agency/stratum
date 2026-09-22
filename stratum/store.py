"""Versioned sources and a bounded lexical index; originals remain addressable."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time

from .core import StratumError, digest, dump, words


EXCLUDED = {".git", "node_modules", ".venv", "venv", "__pycache__", ".stratum",
            "dist", "build", "coverage", ".next", "vendor", "target"}
EXTENSIONS = set(".py .ts .tsx .js .jsx .mjs .cjs .rs .go .java .c .h .cpp .cs .rb .php .swift .kt .sh .md .txt .rst .json .yaml .yml .toml .sql .vue .svelte .html .css".split())
LOCKS = {"package-lock.json", "pnpm-lock.yaml", "bun.lock", "yarn.lock", "Cargo.lock"}


def allowed(path: Path) -> bool:
    return (not any(p in EXCLUDED for p in path.parts)
            and not any(p.startswith(".env") for p in path.parts)
            and path.name not in LOCKS
            and (path.suffix.lower() in EXTENSIONS or path.name in {"Dockerfile", "Makefile"}))


class Store:
    def __init__(self, db: str | Path):
        self.path = Path(db).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.bytes_read = 0
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS scopes(name TEXT PRIMARY KEY, root TEXT);
            CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS scope_filters(name TEXT PRIMARY KEY, prefixes TEXT);
            CREATE TABLE IF NOT EXISTS indexed_formats(source TEXT PRIMARY KEY, version INTEGER);
            CREATE TABLE IF NOT EXISTS blobs(hash TEXT PRIMARY KEY, text TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sources(
                id TEXT PRIMARY KEY, scope TEXT, uri TEXT, kind TEXT,
                hash TEXT, observed REAL, UNIQUE(scope,uri));
            CREATE TABLE IF NOT EXISTS chunks(
                id TEXT PRIMARY KEY, source TEXT, hash TEXT, start INTEGER,
                end INTEGER, text TEXT, symbols TEXT);
            CREATE INDEX IF NOT EXISTS chunks_source ON chunks(source);
            CREATE TABLE IF NOT EXISTS chunk_fts(chunk TEXT PRIMARY KEY, row INTEGER NOT NULL UNIQUE);
            CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
                id UNINDEXED, terms, path, symbols, tokenize='unicode61');
            CREATE TABLE IF NOT EXISTS events(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, body TEXT, at REAL);
            CREATE TABLE IF NOT EXISTS decisions(
                task TEXT, name TEXT, value TEXT, refs TEXT, PRIMARY KEY(task,name));
            CREATE TABLE IF NOT EXISTS decision_scopes(
                task TEXT, name TEXT, scope TEXT, PRIMARY KEY(task,name,scope));
            CREATE TABLE IF NOT EXISTS runs(
                id TEXT PRIMARY KEY, definition TEXT, status TEXT, root TEXT);
            CREATE TABLE IF NOT EXISTS stages(
                run TEXT, stage TEXT, status TEXT, input_hash TEXT, result TEXT,
                PRIMARY KEY(run,stage));
        """)
        if not self.db.execute("SELECT 1 FROM migrations WHERE name='fts_row_map_v1'").fetchone():
            # One-time linear migration; source updates subsequently remove FTS
            # rows by rowid instead of scanning the entire virtual table per file.
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO chunk_fts SELECT id,rowid FROM search")
                self.db.execute("INSERT INTO migrations VALUES('fts_row_map_v1')")
        if "locator" not in {r[1] for r in self.db.execute("PRAGMA table_info(chunks)")}:
            self.db.execute("ALTER TABLE chunks ADD COLUMN locator TEXT")
            self.db.commit()

    def close(self):
        self.db.close()

    def event(self, kind: str, body: dict):
        self.db.execute("INSERT INTO events(kind,body,at) VALUES(?,?,?)", (kind, dump(body), time.time()))

    def _remove_chunks(self, source: str):
        rows = self.db.execute("SELECT m.row FROM chunk_fts m JOIN chunks c ON c.id=m.chunk WHERE c.source=?", (source,)).fetchall()
        self.db.executemany("DELETE FROM search WHERE rowid=?", [(r[0],) for r in rows])
        self.db.execute("DELETE FROM chunk_fts WHERE chunk IN (SELECT id FROM chunks WHERE source=?)", (source,))
        self.db.execute("DELETE FROM chunks WHERE source=?", (source,))

    def ingest(self, scope: str, uri: str, text: str, kind: str = "document") -> str:
        """Register a caller-supplied snapshot. This does not fetch remote freshness."""
        if not scope or not uri or kind not in {"file", "document", "tool", "record"}:
            raise StratumError("A scope, URI and supported kind are required")
        sid = digest(dump([scope, uri]))
        h = digest(text)
        previous = self.db.execute("SELECT hash,kind FROM sources WHERE id=?", (sid,)).fetchone()
        indexed = self.db.execute("SELECT version FROM indexed_formats WHERE source=?", (sid,)).fetchone()
        if previous and previous["hash"] == h and previous["kind"] == kind and indexed and indexed[0] == 2:
            self.db.execute("UPDATE sources SET observed=? WHERE id=?", (time.time(), sid))
            return h
        self.db.execute("INSERT OR IGNORE INTO blobs VALUES(?,?)", (h, text))
        self.db.execute("INSERT OR REPLACE INTO sources VALUES(?,?,?,?,?,?)",
                        (sid, scope, uri, kind, h, time.time()))
        if previous:
            self._remove_chunks(sid)
        symbols = {}
        if uri.endswith(".py"):
            try:
                tree = ast.parse(text)
                symbols = {node.lineno: node.name for node in ast.walk(tree)
                           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
            except (SyntaxError, ValueError, RecursionError):
                pass  # The lexical representation remains valid for incomplete source.
        lines = text.splitlines(keepends=True)
        for offset in range(0, len(lines), 32):
            start, end = max(0, offset - 4), min(len(lines), offset + 36)
            body = "".join(lines[start:end])
            names = " ".join(name for line, name in symbols.items() if start < line <= end)
            cid = digest(dump([sid, h, start + 1, end]))
            self.db.execute("INSERT INTO chunks(id,source,hash,start,end,text,symbols) VALUES(?,?,?,?,?,?,?)",
                            (cid, sid, h, start + 1, end, body, names))
            inserted = self.db.execute("INSERT INTO search VALUES(?,?,?,?)",
                                       (cid, " ".join(words(body)), " ".join(words(uri)), names))
            self.db.execute("INSERT INTO chunk_fts VALUES(?,?)", (cid, inserted.lastrowid))
        # Minified JSON and oversized JSON fields cannot be usefully selected by
        # line windows. Index typed leaf projections with explicit structural
        # locators. They are not verbatim source-line excerpts.
        if any(len(line.encode()) > 4000 for line in lines) and text.lstrip().startswith(("{", "[")):
            def unique_object(pairs):
                obj = {}
                for key, value in pairs:
                    if key in obj:
                        raise ValueError("Ambiguous duplicate JSON key")
                    obj[key] = value
                return obj
            try:
                document = json.loads(text, object_pairs_hook=unique_object)
                pending = [([], document)]
                count = 0
                while pending and count < 20000:
                    path, value = pending.pop()
                    count += 1
                    if isinstance(value, dict) and value:
                        pending.extend(([*path, k], v) for k, v in reversed(list(value.items())))
                    elif isinstance(value, list) and value:
                        pending.extend(([*path, i], v) for i, v in reversed(list(enumerate(value))))
                    else:
                        projection = dump({"path": path, "value": value})
                        if len(projection.encode()) > 4000:
                            continue  # Never silently truncate a field value.
                        cid = digest(dump([sid, h, "json", path]))
                        locator = dump({"format": "json", "path": path, "representation": "parsed_value_not_verbatim_lines"})
                        self.db.execute("INSERT INTO chunks VALUES(?,?,?,?,?,?,?,?)", (cid, sid, h, 1, 1, projection, "", locator))
                        inserted = self.db.execute("INSERT INTO search VALUES(?,?,?,?)", (cid, " ".join(words(projection)), " ".join(words(uri)), ""))
                        self.db.execute("INSERT INTO chunk_fts VALUES(?,?)", (cid, inserted.lastrowid))
            except (ValueError, RecursionError):
                pass  # Invalid/ambiguous JSON remains available as original text.
        self.db.execute("INSERT OR REPLACE INTO indexed_formats VALUES(?,?)", (sid, 2))
        self.event("source_changed", {"scope": scope, "uri": uri, "before": previous[0] if previous else None, "after": h})
        return h

    def index(self, scope: str, root: str | Path | None = None, max_bytes: int = 2_000_000,
              include: list[str] | None = None) -> dict:
        saved = self.db.execute("SELECT root FROM scopes WHERE name=?", (scope,)).fetchone()
        if root is None and not saved:
            raise StratumError(f"Scope {scope!r} is not a filesystem scope")
        root = Path(root if root is not None else saved[0]).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise StratumError("Index root must be a directory")
        if saved and saved[0] != str(root):
            raise StratumError("A scope cannot silently change repository roots")
        prior_filter = self.db.execute("SELECT prefixes FROM scope_filters WHERE name=?", (scope,)).fetchone()
        if include is None:
            include = json.loads(prior_filter[0]) if prior_filter else []
        include = sorted(set(include))
        if any(Path(p).is_absolute() or ".." in Path(p).parts or not p for p in include):
            raise StratumError("Include prefixes must be relative paths within the root")
        if prior_filter and json.loads(prior_filter[0]) != include:
            raise StratumError("Index scope filters are immutable; register a new scope")
        # rg respects ignore files and returns filenames as NUL-delimited bytes.
        args = ["rg", "--files", "--hidden", "-0"]
        for directory in sorted(EXCLUDED):
            args.extend(["-g", f"!**/{directory}/**"])
        try:
            proc = subprocess.run(args, cwd=root, capture_output=True, timeout=120)
        except FileNotFoundError as exc:
            raise StratumError("ripgrep (rg) is required for repository inventory") from exc
        if proc.returncode not in {0, 1}:
            raise StratumError(f"Inventory failed: {proc.stderr.decode(errors='replace')[:400]}")
        before = {r["uri"]: r["hash"] for r in self.db.execute(
            "SELECT uri,hash FROM sources WHERE scope=? AND kind='file'", (scope,))}
        stats = {"scope": scope, "files": 0, "changed": 0, "removed": 0,
                 "bytes_read": 0, "skipped": 0, "coverage": "eligible text files visible to rg; not a complete semantic graph"}
        seen = set()
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO scopes VALUES(?,?)", (scope, str(root)))
            self.db.execute("INSERT OR IGNORE INTO scope_filters VALUES(?,?)", (scope, dump(include)))
            for raw in sorted(proc.stdout.split(b"\0")):
                if not raw:
                    continue
                rel = Path(os.fsdecode(raw))
                path = root / rel
                if include and not any(rel == Path(p) or rel.is_relative_to(p) for p in include):
                    continue
                if not allowed(rel):
                    stats["skipped"] += 1
                    continue
                try:
                    if path.is_symlink() or not path.resolve().is_relative_to(root):
                        stats["skipped"] += 1
                        continue
                    if path.stat().st_size > max_bytes:
                        stats["skipped"] += 1
                        continue
                    data = path.read_bytes()
                    self.bytes_read += len(data)
                    if len(data) > max_bytes or b"\0" in data:
                        stats["skipped"] += 1
                        continue
                    text = data.decode("utf-8")
                except (OSError, UnicodeError):
                    stats["skipped"] += 1
                    continue
                uri = rel.as_posix()
                seen.add(uri)
                stats["files"] += 1
                stats["bytes_read"] += len(data)
                h = self.ingest(scope, uri, text, "file")
                stats["changed"] += before.get(uri) != h
            for uri in before.keys() - seen:
                sid = digest(dump([scope, uri]))
                self._remove_chunks(sid)
                self.db.execute("DELETE FROM sources WHERE id=?", (sid,))
                stats["removed"] += 1
                self.event("source_removed", {"scope": scope, "uri": uri})
            self.event("index", stats)
        return stats

    def snapshot(self, scopes: list[str]) -> str:
        if not scopes:
            raise StratumError("At least one scope is required")
        rows = self.db.execute(
            f"SELECT scope,uri,hash FROM sources WHERE scope IN ({','.join('?' for _ in scopes)}) ORDER BY scope,uri", scopes)
        return digest(dump([list(r) for r in rows]))

    def search(self, query: str, scopes: list[str], limit: int = 80) -> list[dict]:
        if not scopes or not 1 <= limit <= 500:
            raise StratumError("Search requires scopes and a limit from 1 to 500")
        terms = sorted(set(words(query)))[:32]
        if not terms:
            return []
        match = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)
        sql = f"""SELECT c.*, s.scope, s.uri, s.kind, bm25(search,0,1,2,2) AS rank
                  FROM search JOIN chunks c ON c.id=search.id
                  JOIN sources s ON s.id=c.source
                  WHERE search MATCH ? AND s.scope IN ({','.join('?' for _ in scopes)})
                  ORDER BY rank,c.id LIMIT ?"""
        return [dict(r) for r in self.db.execute(sql, [match, *scopes, limit])]

    def fresh(self, chunk: dict) -> bool:
        row = self.db.execute("SELECT s.*, p.root FROM sources s LEFT JOIN scopes p ON p.name=s.scope WHERE s.id=?", (chunk["source"],)).fetchone()
        if not row or row["hash"] != chunk["hash"]:
            return False
        if row["kind"] == "file":
            root = Path(row["root"])
            path = root / row["uri"]
            try:
                if path.is_symlink() or not path.resolve().is_relative_to(root):
                    return False
                data = path.read_bytes()
                self.bytes_read += len(data)
                return digest(data) == row["hash"]
            except OSError:
                return False
        return True  # Latest ingested snapshot, explicitly not live remote freshness.

    def expand(self, ref: str) -> dict:
        row = self.db.execute("SELECT c.*,s.scope,s.uri,s.kind FROM chunks c JOIN sources s ON s.id=c.source WHERE c.id=?", (ref,)).fetchone()
        if not row or not self.fresh(dict(row)):
            raise StratumError("Evidence is missing or stale; refresh the source and research again")
        return dict(row)
