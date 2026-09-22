"""Candidate-copy edit/test/repair runner with frozen inputs and explicit promotion.

The copy isolates ordinary writes from the original; it is NOT an OS sandbox.
Verifier argv is trusted operator configuration. Do not execute hostile code on
your host; use an external container/sandbox when handling untrusted projects.
"""
from __future__ import annotations

import difflib
import json
import os
from pathlib import Path
import stat
import tempfile
import time
import xml.etree.ElementTree as ET

from .compiler import Compiler
from .core import StratumError, BudgetError, digest, dump
from .lease import workspace_lease
from .store import EXCLUDED
from .workflow import command, junit
from .signals import failure_signal
from .locations import failure_locations
from .patches import apply_hunks, require_visible


SKIP = EXCLUDED | {".pytest_cache", ".mypy_cache", ".ruff_cache"}
PROTOCOL = {"format": "Return one JSON object, no Markdown.", "action": "edit, research or abstain",
            "edits": [{"path": "exact writable relative path", "version": "current source SHA256, or null for a new file",
                       "find": "one exact existing substring; empty only for a new file", "replace": "replacement text"}],
            "query": "For action research only: one focused question or set of source symbols to retrieve locally",
            "reason": "short explanation", "rules": "Never modify acceptance tests. Do not run commands. Each edit must have a unique exact match. Use action research and edits [] to request missing evidence; abstain if the task cannot be completed."}

UNIFIED_PROTOCOL = {**PROTOCOL,
    'edits':[{'path':'exact writable relative path', 'version':'current source SHA256, or null for a new file',
              'diff':'unified @@ -old_start,count +new_start,count @@ hunks; no ---/+++ file headers'}],
    'rules':'Never modify acceptance tests or run commands. Use exact context and original absolute line numbers; remove display line labels. No offsets or fuzz. All old hunk lines must be visible in current evidence; research missing lines. Multiple nonoverlapping hunks per file, one edit per path. New files use null version and -0,0. Preserve line endings; use explicit no-newline markers for unterminated EOF. Research has edits []; abstain if insufficient.'}


def safe_path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise StratumError("Invalid relative edit path")
    rel = Path(relative)
    if rel.as_posix() != relative:
        raise StratumError("Use canonical relative paths without dot prefixes or repeated separators")
    if rel.is_absolute() or any(p in {"..", ".", ""} or p in SKIP or p.startswith(".env") for p in rel.parts):
        raise StratumError("Path is outside the allowed source surface")
    path = root / rel
    if any((root / Path(*rel.parts[:i])).is_symlink() for i in range(1, len(rel.parts) + 1)):
        raise StratumError("Symlink paths are not writable")
    if not path.resolve().is_relative_to(root):
        raise StratumError("Path escapes workspace")
    return path


def manifest(root: Path) -> dict:
    result, total = {}, 0
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith(".env"))
        for name in [*dirs, *sorted(files)]:
            path = Path(folder) / name
            if path.is_symlink():
                raise StratumError("Candidate copying refuses symlinks; provide an explicit link-free workspace")
        for name in sorted(files):
            if name in SKIP or name.startswith(".env"):
                continue
            path = Path(folder) / name
            if not stat.S_ISREG(path.stat().st_mode):
                raise StratumError("Special files are not supported")
            size = path.stat().st_size
            total += size
            if size > 20_000_000 or total > 200_000_000 or len(result) >= 10000:
                raise StratumError("Candidate exceeds copy limits (20 MB/file, 200 MB, 10000 files)")
            result[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    return result


def permissions(root: Path, snapshot: dict) -> dict:
    return {name: stat.S_IMODE(safe_path(root, name).stat().st_mode) for name in snapshot}


def replace_file(path: Path, content: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    fd, temporary = tempfile.mkstemp(prefix=".stratum-write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def install_preserving_displaced(path: Path, content: bytes, expected: str | None, mode: int,
                                backup_dir: Path):
    """Never overwrite a concurrent writer's inode during explicit promotion.

    Move the displaced original into a same-filesystem recovery directory, then
    install via exclusive hard-link creation. A brief missing-path window is
    possible; a conflict or interruption requires explicit reconciliation.
    """
    backup_dir.mkdir(parents=True, exist_ok=True)
    displaced, staged = backup_dir / "displaced", backup_dir / "proposed"
    if displaced.exists() or displaced.is_symlink() or staged.exists():
        raise StratumError("Promotion recovery files already exist")
    replace_file(staged, content)
    staged.chmod(mode)
    if expected is not None:
        os.rename(path, displaced)
        if (displaced.is_symlink() or not displaced.is_file() or digest(displaced.read_bytes()) != expected
                or stat.S_IMODE(displaced.stat().st_mode) != mode):
            # Restore exclusively if no other writer has recreated the path.
            # Regardless of conflicts, the displaced original remains recoverable.
            try:
                os.link(displaced, path, follow_symlinks=False)
            except FileExistsError:
                pass
            raise StratumError(f"Concurrent edit preserved at {displaced}; reconcile promotion")
    try:
        os.link(staged, path)
    except FileExistsError as exc:
        raise StratumError(f"Concurrent destination preserved; recovery files: {backup_dir}") from exc


def prepare_edits(root: Path, edits: list, writable: list[str], *, edit_format='substring', evidence=None) -> list[tuple[Path, bytes]]:
    if edit_format not in {'substring', 'unified'}:
        raise StratumError('Unknown edit format')
    if not isinstance(edits, list) or not 1 <= len(edits) <= 20:
        raise StratumError("A proposal must contain 1..20 edits")
    pending, seen = [], set()
    for edit in edits:
        fields = {'path', 'version', 'diff'} if edit_format=='unified' else {'path', 'version', 'find', 'replace'}
        if not isinstance(edit, dict) or set(edit) != fields:
            raise StratumError("Invalid edit fields")
        relative = edit["path"]
        if relative not in writable or relative in seen:
            raise StratumError("Edit path is protected, unapproved or duplicated")
        seen.add(relative)
        path = safe_path(root, relative)
        if edit_format=='substring' and (not isinstance(edit["find"], str) or not isinstance(edit["replace"], str)):
            raise StratumError("Edits must contain strings")
        before = path.read_bytes() if path.exists() else None
        if edit_format=='unified':
            if (digest(before) if before is not None else None) != edit['version']:
                raise StratumError('Edit precondition is stale')
            text, ranges = apply_hunks(before.decode('utf-8') if before is not None else '', edit['diff'])
            if evidence is not None:
                require_visible(ranges, evidence, relative, edit['version'])
            after = text.encode('utf-8')
        elif before is not None:
            if digest(before) != edit["version"]:
                raise StratumError("Edit precondition is stale")
            text = before.decode("utf-8")
            if not edit["find"] or text.count(edit["find"]) != 1:
                raise StratumError("Edit must match exactly one substring")
            after = text.replace(edit["find"], edit["replace"], 1).encode()
        else:
            if edit["version"] is not None or edit["find"]:
                raise StratumError("New files require null version and empty find")
            after = edit["replace"].encode()
        if len(after) > 2_000_000:
            raise StratumError("Edited file exceeds 2 MB")
        pending.append((path, after))
    return pending


class CodingRun:
    def __init__(self, compiler: Compiler):
        self.compiler, self.store = compiler, compiler.store
        self.store.db.execute("CREATE TABLE IF NOT EXISTS coding_runs(id TEXT PRIMARY KEY, identity TEXT, state TEXT)")
        self.store.db.commit()

    def save(self, state, identity):
        with self.store.db:
            self.store.db.execute("INSERT OR REPLACE INTO coding_runs VALUES(?,?,?)", (state["run"], identity, dump(state)))

    def run(self, spec: dict, root: Path, run_id: str):
        root = root.resolve(strict=True)
        with workspace_lease(root):
            return self._run(spec, root, run_id)

    def _run(self, spec, root, run_id):
        allowed = {"objective", "writable", "adapter", "verifier", "requirements", "budget", "max_rounds", "timeout", "deadline", "min_tests",
                   "total_input_budget", "max_response_bytes", "dependency_depth", "failure_context", "edit_format"}
        if not isinstance(spec, dict) or not isinstance(run_id, str) or not run_id or set(spec) - allowed:
            raise StratumError("Unknown coding setting or missing run ID")
        writable = spec.get("writable")
        edit_format = spec.get('edit_format', 'substring')
        if edit_format not in ('substring', 'unified'):
            raise StratumError('edit_format must be substring or unified')
        if type(spec.get('failure_context', False)) is not bool:
            raise StratumError('failure_context must be a boolean')
        if (not isinstance(writable, list) or not writable or not all(isinstance(p, str) for p in writable)
                or len(set(writable)) != len(writable)):
            raise StratumError("Supply exact unique writable paths")
        for path in writable:
            safe_path(root, path)
        for key in ("adapter", "verifier"):
            if not isinstance(spec.get(key), list) or not spec[key] or not all(isinstance(x, str) and x for x in spec[key]):
                raise StratumError(f"{key} must be trusted argv")
        if not any("{report}" in x for x in spec["verifier"]):
            raise StratumError("Verifier argv must contain a {report} placeholder for a fresh JUnit report")
        if not isinstance(spec.get("objective"), str) or not spec["objective"].strip():
            raise StratumError("Coding objective required")
        if not isinstance(spec.get("requirements", []), list) or not all(isinstance(s, str) for s in spec.get("requirements", [])):
            raise StratumError("Requirements must be strings")
        limits = {"budget": (12000, 500, 100000), "max_rounds": (3, 1, 10), "timeout": (180, 1, 3600), "deadline": (900, 1, 86400), "min_tests": (1, 1, 100000)}
        settings = {}
        for name, (default, lo, hi) in limits.items():
            value = spec.get(name, default)
            if type(value) is not int or not lo <= value <= hi:
                raise StratumError(f"Invalid {name}")
            settings[name] = value
        for name, default, lo, hi in [('total_input_budget', settings['budget'] * settings['max_rounds'], 1, 1_000_000),
                                      ('max_response_bytes', 64000, 100, 4_000_000), ('dependency_depth', 1, 0, 2)]:
            value = spec.get(name, default)
            if type(value) is not int or not lo <= value <= hi:
                raise StratumError(f'Invalid {name}')
            settings[name] = value
        identity = digest(dump({"spec": spec, "root": str(root), "meter": self.compiler.meter.name}))
        existing = self.store.db.execute("SELECT * FROM coding_runs WHERE id=?", (run_id,)).fetchone()
        if existing:
            if existing["identity"] != identity:
                raise StratumError("Coding run identity changed")
            old = json.loads(existing["state"])
            if old["status"] in {"copying", "calling", "applying", "verifying", "promoting"}:
                raise StratumError("Interrupted effect requires reconciliation; no automatic replay")
            return {**old, "historical_record": True}
        directory = self.store.path.parent / "coding-runs" / digest(run_id)
        candidate = directory / "workspace"
        if self.store.path.is_relative_to(root) and not any(p in SKIP for p in self.store.path.relative_to(root).parts[:-1]):
            raise StratumError("Keep the database outside the source tree or in an excluded .stratum directory")
        if directory.exists():
            raise StratumError("Unowned/unfinished candidate directory already exists")
        baseline = manifest(root)
        baseline_permissions = permissions(root, baseline)
        directory.mkdir(parents=True)
        candidate.mkdir()
        originals = directory / "originals"
        state = {"run": run_id, "status": "copying", "root": str(root), "candidate": str(candidate),
                 "baseline": baseline, "baseline_permissions": baseline_permissions,
                 "writable": writable, "receipts": [], "rounds": [], "input_units": 0,
                 "meter": self.compiler.meter.name, "started_at": time.time(), "verified_outcome": False}
        state['limits'] = settings
        self.save(state, identity)
        for relative, expected in baseline.items():
            src = safe_path(root, relative)
            data = src.read_bytes()
            if digest(data) != expected:
                raise StratumError("Source changed while copying")
            target = candidate / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(stat.S_IMODE(src.stat().st_mode))
            if relative in writable:
                backup = originals / relative
                backup.parent.mkdir(parents=True, exist_ok=True)
                backup.write_bytes(data)
        if manifest(root) != baseline or permissions(root, baseline) != baseline_permissions:
            raise StratumError("Source changed while copying")
        scope = "coding-" + digest(run_id)
        self.store.index(scope, candidate)
        frozen = {k: v for k, v in baseline.items() if k not in writable}

        def remaining():
            seconds = settings["deadline"] - (time.time() - state["started_at"])
            if seconds <= 0:
                raise StratumError("Coding deadline exhausted")
            return min(settings["timeout"], seconds)

        def verify():
            state["status"] = "verifying"
            self.save(state, identity)
            before = manifest(candidate)
            before_permissions = permissions(candidate, before)
            if {k: v for k, v in before.items() if k not in writable} != frozen:
                raise StratumError("Protected acceptance/source files changed")
            report = candidate / ".stratum" / f"verify-{len(state['receipts'])}.xml"
            if report.parent.is_symlink():
                raise StratumError("Verification directory cannot be a symlink")
            report.parent.mkdir(exist_ok=True)
            if report.exists() or report.is_symlink():
                raise StratumError("Verification report must be new")
            argv = [part.replace("{report}", str(report)) for part in spec["verifier"]]
            # Verifiers do not inherit model credentials. This is environmental
            # hygiene, not a substitute for an OS execution sandbox.
            env = {k: v for k, v in os.environ.items() if k in {"PATH", "SYSTEMROOT", "LANG", "LC_ALL", "TMPDIR"}}
            env.update({"PYTHONDONTWRITEBYTECODE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"})
            raw = command(argv, candidate, remaining(), env=env)
            if report.is_symlink() or report.parent.is_symlink():
                raise StratumError("Verification report became a symlink")
            counts = junit(report) if report.is_file() else {"tests": 0, "failures": 0, "errors": 1, "skipped": 0}
            after = manifest(candidate)
            after_permissions = permissions(candidate, after)
            modes_unchanged = before_permissions == after_permissions
            log_path = directory / f"verify-{len(state['receipts'])}.json"
            log_path.write_text(dump(raw))
            passed = (raw["exit_code"] == 0 and not raw["timed_out"] and not raw["output_limit_exceeded"]
                      and counts["tests"] - counts["skipped"] >= settings["min_tests"]
                      and not counts["failures"] and not counts["errors"] and before == after and modes_unchanged)
            receipt = {"passed": passed, "exit_code": raw["exit_code"], "counts": counts,
                       "snapshot": digest(dump(after)), "inputs_unchanged": before == after,
                       "permissions_unchanged": modes_unchanged,
                       "report_hash": digest(report.read_bytes()) if report.is_file() else None,
                       "log": str(log_path), "log_hash": digest(dump(raw)), "latency_ms": raw["latency_ms"],
                       "diagnostics": failure_signal(report, raw['stdout'], raw['stderr']) if report.is_file() else
                                      {'source':'missing_report', 'text':'Verifier did not produce its required JUnit report'}}
            state["receipts"].append(receipt)
            if not passed and report.is_file() and spec.get('failure_context', False):
                receipt['source_locations'] = failure_locations(report, candidate, before)
            if before != after or not modes_unchanged:
                raise StratumError("Verifier changed source inputs; invalid verification")
            if raw["timed_out"] or raw["output_limit_exceeded"] or counts["tests"] - counts["skipped"] < settings["min_tests"]:
                raise StratumError("Verifier did not execute the required tests within its limits")
            return receipt, after, after_permissions

        try:
            receipt, checked_files, checked_permissions = verify()
            if receipt["passed"]:
                state.update(status="already_passes", verified_outcome=True, verified_manifest=checked_files,
                             verified_permissions=checked_permissions)
                self.save(state, identity)
                return state
            focus = spec["objective"] + " " + " ".join(writable)
            researched = {' '.join(focus.casefold().split())}
            visited_versions = {digest(dump(checked_files))}
            for iteration in range(1, settings["max_rounds"] + 1):
                before = manifest(candidate)
                before_permissions = permissions(candidate, before)
                available = settings['total_input_budget'] - state['input_units']
                if available <= 0:
                    state['status'] = 'input_budget_exhausted'
                    break
                try:
                    packet = self.compiler.research(focus, [scope], min(settings['budget'], available),
                        required=spec.get("requirements", []), objective=spec["objective"],
                        response_schema=UNIFIED_PROTOCOL if edit_format=='unified' else PROTOCOL,
                        numbered_lines=edit_format=='unified',
                        seed_paths=writable[:16], dependency_depth=settings['dependency_depth'],
                        source_locations=receipt.get('source_locations'),
                        state={"iteration": iteration, "remaining_rounds": settings["max_rounds"] - iteration,
                               "writable": writable, "current_versions": {p: before.get(p) for p in writable},
                               "last_verification": {k: receipt[k] for k in ("passed", "counts", "diagnostics")}})
                except BudgetError:
                    if available < settings['budget']:
                        state['status'] = 'input_budget_exhausted'
                        break
                    raise
                state["status"] = "calling"
                state["input_units"] += packet["stats"]["units"]
                attempt = {"iteration": iteration, "request_hash": packet["request_hash"], "input_units": packet["stats"]["units"]}
                attempt['context_stats'] = packet['stats']
                state["rounds"].append(attempt)
                (directory / f"request-{iteration}.json").write_text(dump(packet["request"]))
                self.save(state, identity)
                raw = command(spec["adapter"], candidate, remaining(), dump(packet["request"]))
                (directory / f"response-{iteration}.json").write_text(dump(raw))
                if raw["exit_code"] or raw["timed_out"] or raw["output_limit_exceeded"]:
                    raise StratumError("Coding model adapter failed; inspect candidate response log")
                if len(raw['stdout'].encode()) > settings['max_response_bytes']:
                    raise StratumError('Model response exceeds max_response_bytes')
                if manifest(candidate) != before or permissions(candidate, before) != before_permissions:
                    raise StratumError("Adapter mutated source outside the edit protocol")
                reply = json.loads(raw["stdout"])
                if not isinstance(reply, dict) or set(reply) - {"action", "edits", "reason", "usage", "query"}:
                    raise StratumError("Invalid coding response")
                attempt["usage"] = reply.get("usage")
                if reply.get("action") == "abstain":
                    state.update(status="abstained", reason=reply.get("reason", ""))
                    break
                if reply.get("action") == "research":
                    query = reply.get("query")
                    if not isinstance(query, str) or not query.strip() or len(query) > 2000 or reply.get("edits", []):
                        raise StratumError("Research requires a bounded nonempty query and no edits")
                    normalized_query = ' '.join(query.casefold().split())
                    if normalized_query in researched:
                        state.update(status="stalled", reason="Repeated research request")
                        break
                    focus = query
                    researched.add(normalized_query)
                    attempt["action"] = "research"
                    state["status"] = "researched"
                    self.save(state, identity)
                    continue
                if reply.get("action") != "edit":
                    raise StratumError("Coding response must edit, research or abstain")
                pending = prepare_edits(candidate, reply.get("edits"), writable, edit_format=edit_format,
                                        evidence=packet['request']['evidence'])
                proposed = dict(before)
                for path, data in pending:
                    proposed[path.relative_to(candidate).as_posix()] = digest(data)
                proposed_key = digest(dump(proposed))
                if proposed_key in visited_versions:
                    state.update(status='stalled', reason='No-op edit or previously tested source state')
                    break
                visited_versions.add(proposed_key)
                state["status"] = "applying"
                self.save(state, identity)
                for path, data in pending:
                    replace_file(path, data)
                self.store.index(scope)
                receipt, checked_files, checked_permissions = verify()
                if receipt["passed"]:
                    state.update(status="verified_candidate", verified_outcome=True, verified_manifest=checked_files,
                                 verified_permissions=checked_permissions)
                    break
            else:
                state["status"] = "repair_budget_exhausted"
        except (StratumError, ValueError, OSError, TypeError, ET.ParseError) as exc:
            state.update(status="failed", error=str(exc))
        self.save(state, identity)
        patches = []
        for relative in writable:
            try:
                old_path, new_path = safe_path(originals, relative), safe_path(candidate, relative)
                old = old_path.read_bytes().decode() if old_path.is_file() else ""
                new = new_path.read_bytes().decode() if new_path.is_file() else ""
            except (ValueError, OSError):
                state["patch_incomplete"] = True
                continue
            patches.extend(difflib.unified_diff(old.splitlines(True), new.splitlines(True), fromfile="a/" + relative, tofile="b/" + relative))
        patch_path = directory / "candidate.patch"
        patch_path.write_text("".join(patches))
        state["patch"] = str(patch_path)
        self.save(state, identity)
        return state

    def promote(self, run_id: str):
        row = self.store.db.execute("SELECT * FROM coding_runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise StratumError("Unknown coding run")
        state = json.loads(row["state"])
        root, candidate = Path(state["root"]), Path(state["candidate"])
        with workspace_lease(root):
            if state["status"] != "verified_candidate":
                raise StratumError("Only a verified candidate can be applied")
            if "baseline_permissions" not in state or "verified_permissions" not in state:
                raise StratumError("Legacy candidate lacks permission evidence; create a new verified run")
            if (manifest(root) != state["baseline"] or manifest(candidate) != state["verified_manifest"]
                    or permissions(root, state["baseline"]) != state["baseline_permissions"]
                    or permissions(candidate, state["verified_manifest"]) != state["verified_permissions"]):
                raise StratumError("Original or candidate changed after verification")
            changes = []
            for relative in state["writable"]:
                if state["baseline"].get(relative) != state["verified_manifest"].get(relative):
                    data = safe_path(candidate, relative).read_bytes()
                    if digest(data) != state["verified_manifest"][relative]:
                        raise StratumError("Candidate changed while preparing promotion")
                    changes.append((safe_path(root, relative), data))
            state["status"] = "promoting"
            state["recovery_paths"] = {p.relative_to(root).as_posix(): str(p.parent / ".stratum" / "promotions" / digest(run_id) / digest(p.name)) for p, _ in changes}
            self.save(state, row["identity"])
            # Not a multi-file transaction. The durable promoting marker prevents
            # replay; displaced originals are retained even on concurrent edits.
            for path, data in changes:
                relative = path.relative_to(root).as_posix()
                recovery = Path(state["recovery_paths"][relative])
                if recovery.resolve() != recovery:
                    raise StratumError("Promotion recovery directory contains a symlink")
                install_preserving_displaced(path, data, state["baseline"].get(relative),
                                             state["verified_permissions"][relative], recovery)
            if manifest(root) != state["verified_manifest"] or permissions(root, state["verified_manifest"]) != state["verified_permissions"]:
                raise StratumError("Workspace changed during promotion; reconcile the promoting marker")
            state.update(status="applied", applied_paths=[p.relative_to(root).as_posix() for p, _ in changes])
            self.save(state, row["identity"])
            return state
