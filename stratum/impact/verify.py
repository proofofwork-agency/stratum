"""Trusted-repository shadow verification: priority first, full suite as oracle.

unittest discovery and tests execute project code. This is not an OS sandbox.
The priority stage uses a bounded byte copy; the full suite runs on the original
trusted checkout. Use an external containment boundary for untrusted code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

from .plan import SCHEMA as PLAN_SCHEMA, canonical, flatten, sha256, source_path, test_directory


SCHEMA = "stratum.impact-verification/1"
BOUNDARY = ("Trusted repository only. The priority phase copies repository files, "
            "but external services, shared temporary paths and host processes are not isolated. "
            "The full suite runs on the original checkout; no OS sandbox is provided.")
SNAPSHOT_EXCLUDED = frozenset({".git", ".venv", ".stratum", "node_modules", "__pycache__",
                               "build", "dist", ".pytest_cache", ".mypy_cache", ".ruff_cache"})
MAX_SNAPSHOT_BYTES = 200_000_000
MAX_SNAPSHOT_FILES = 10_000


def copy_priority_snapshot(root: Path, destination: Path) -> dict:
    """Copy regular files by value; fail instead of aliasing a symlink or device."""
    files, total, manifest = 0, 0, {}
    def walk_error(error):
        raise ValueError(f"Snapshot walk failed: {error}") from error

    for folder, dirs, names in os.walk(root, followlinks=False, onerror=walk_error):
        relative = Path(folder).relative_to(root)
        target_folder = destination / relative
        target_folder.mkdir(parents=True, exist_ok=True)
        kept = []
        for name in sorted(dirs):
            if name in SNAPSHOT_EXCLUDED or name.endswith(".egg-info"):
                continue
            path = Path(folder) / name
            if path.is_symlink():
                raise ValueError(f"Snapshot refuses directory symlink: {path.relative_to(root)}")
            kept.append(name)
        dirs[:] = kept
        for name in sorted(names):
            if name in SNAPSHOT_EXCLUDED or name.endswith((".pyc", ".pyo")):
                continue
            source = Path(folder) / name
            mode = source.lstat().st_mode
            if stat.S_ISLNK(mode):
                raise ValueError(f"Snapshot refuses file symlink: {source.relative_to(root)}")
            if not stat.S_ISREG(mode):
                raise ValueError(f"Snapshot refuses non-regular file: {source.relative_to(root)}")
            size = source.stat().st_size
            files += 1
            total += size
            if files > MAX_SNAPSHOT_FILES or total > MAX_SNAPSHOT_BYTES:
                raise ValueError("Priority snapshot exceeds file or byte limit")
            target = target_folder / name
            shutil.copy2(source, target, follow_symlinks=False)
            copied = sha256(target.read_bytes())
            if copied != sha256(source.read_bytes()):
                raise ValueError(f"Source changed while copying: {source.relative_to(root)}")
            manifest[source.relative_to(root).as_posix()] = copied
    return {"files": files, "bytes": total, "manifest_sha256": sha256(canonical(manifest)),
            "excluded": sorted(SNAPSHOT_EXCLUDED)}


def check_plan(root: Path, plan: dict) -> None:
    if plan.get("schema") != PLAN_SCHEMA or plan.get("full_suite_required") is not True:
        raise ValueError("Unsupported or incomplete test plan")
    claimed = plan.get("plan_sha256")
    if not isinstance(claimed, str) or claimed != sha256(canonical({k: v for k, v in plan.items() if k != "plan_sha256"})):
        raise ValueError("Test plan digest mismatch")
    entries = plan.get("ordered_tests")
    if not isinstance(entries, list) or not entries or plan.get("test_count") != len(entries):
        raise ValueError("Test plan has no complete inventory")
    ids = [entry.get("id") for entry in entries if isinstance(entry, dict)]
    if len(ids) != len(entries) or any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Invalid or duplicate test IDs")
    if any(entry.get("tier") not in {"changed_test_file", "static_import", "unknown"} for entry in entries):
        raise ValueError("Unknown test priority tier")
    if not isinstance(plan.get("tests_dir"), str):
        raise ValueError("Missing test directory")
    test_directory(root, plan["tests_dir"])
    for key in ("changed_sha256", "test_source_sha256"):
        values = plan.get(key)
        if not isinstance(values, dict) or not values:
            raise ValueError(f"Missing {key}")
        for name, expected in values.items():
            if not isinstance(expected, str) or sha256(source_path(root, name).read_bytes()) != expected:
                raise ValueError(f"Stale source: {name}")


class TimedResult(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.started = time.monotonic()
        self.first_failure = None
        self.ran_ids = []

    def startTest(self, test):
        self.ran_ids.append(test.id())
        super().startTest(test)

    def _record_failure(self, test, kind):
        if self.first_failure is None:
            self.first_failure = {"id": test.id(), "kind": kind,
                                  "elapsed_seconds": round(time.monotonic() - self.started, 6)}

    def addFailure(self, test, err):
        self._record_failure(test, "failure")
        super().addFailure(test, err)

    def addError(self, test, err):
        self._record_failure(test, "error")
        super().addError(test, err)

    def addUnexpectedSuccess(self, test):
        self._record_failure(test, "unexpected_success")
        super().addUnexpectedSuccess(test)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self._record_failure(test, "subtest_failure")
        super().addSubTest(test, subtest, err)


def worker(root: Path, plan: dict, mode: str, destination: Path) -> None:
    check_plan(root, plan)
    loader = unittest.TestLoader()
    sys.path.insert(0, str(root))
    try:
        suite = loader.discover(str(test_directory(root, plan["tests_dir"])), pattern="test_*.py")
    finally:
        sys.path.pop(0)
    if loader.errors:
        raise ValueError("Test discovery failed: " + "\n".join(loader.errors))
    tests = list(flatten(suite))
    by_id = {test.id(): test for test in tests}
    expected = [entry["id"] for entry in plan["ordered_tests"]]
    if len(by_id) != len(tests) or set(by_id) != set(expected):
        raise ValueError("Discovered test universe differs from plan")
    selected = ([entry["id"] for entry in plan["ordered_tests"] if entry["tier"] != "unknown"]
                if mode == "priority" else [test.id() for test in tests])
    result = TimedResult()
    started = time.monotonic()
    unittest.TestSuite([by_id[test_id] for test_id in selected]).run(result)
    elapsed = round(time.monotonic() - started, 6)
    try:
        check_plan(root, plan)
        unchanged = True
    except ValueError:
        unchanged = False
    outcome = {"mode": mode, "planned_ids": selected, "ran_ids": result.ran_ids,
               "tests_run": result.testsRun, "failures": [test.id() for test, _ in result.failures],
               "errors": [test.id() for test, _ in result.errors], "skipped": [test.id() for test, _ in result.skipped],
               "unexpected_successes": [test.id() for test in result.unexpectedSuccesses],
               "first_failure": result.first_failure, "elapsed_seconds": elapsed,
               "source_unchanged": unchanged,
               "passed": result.wasSuccessful() and unchanged and result.ran_ids == selected}
    destination.write_bytes(canonical(outcome) + b"\n")


def _log_digest(stream) -> dict:
    stream.seek(0)
    digest = hashlib.sha256()
    size = 0
    for chunk in iter(lambda: stream.read(65536), b""):
        digest.update(chunk)
        size += len(chunk)
    return {"bytes": size, "sha256": digest.hexdigest()}


def run_stage(root: Path, plan_path: Path, mode: str, timeout: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="stratum-impact-stage-") as folder:
        result_path = Path(folder) / "result.json"
        argv = [sys.executable, "-m", "stratum.impact.verify", "--worker", mode,
                "--repo", str(root), "--plan", str(plan_path), "--output", str(result_path)]
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            started = time.monotonic()
            process = subprocess.Popen(argv, cwd=root, stdout=stdout, stderr=stderr,
                                       start_new_session=os.name == "posix")
            timed_out = False
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
                process.wait()
            stage = {"mode": mode, "exit_code": process.returncode, "timed_out": timed_out,
                     "elapsed_seconds": round(time.monotonic() - started, 6),
                     "stdout": _log_digest(stdout), "stderr": _log_digest(stderr)}
            if not timed_out and process.returncode == 0 and result_path.is_file():
                stage["result"] = json.loads(result_path.read_text())
            else:
                stage["result"] = None
            return stage


def verify(root: Path, plan_path: Path, timeout: int = 600) -> dict:
    root = root.resolve(strict=True)
    plan_path = plan_path.resolve(strict=True)
    if not 1 <= timeout <= 3600:
        raise ValueError("Timeout must be between 1 and 3600 seconds")
    plan = json.loads(plan_path.read_text())
    check_plan(root, plan)
    started = time.monotonic()
    priority_count = sum(entry["tier"] != "unknown" for entry in plan["ordered_tests"])
    snapshot = None
    priority = None
    if priority_count:
        with tempfile.TemporaryDirectory(prefix="stratum-impact-snapshot-") as folder:
            copied_root = Path(folder) / "repo"
            copied_root.mkdir()
            copied_root = copied_root.resolve(strict=True)
            snapshot = copy_priority_snapshot(root, copied_root)
            check_plan(copied_root, plan)
            priority = run_stage(copied_root, plan_path, "priority", timeout)
    if priority and priority.get("result") and not priority["result"]["source_unchanged"]:
        return {"schema": SCHEMA, "plan_sha256": plan["plan_sha256"],
                "priority_test_count": priority_count, "snapshot": snapshot,
                "priority": priority, "full_suite": None,
                "first_failure": priority["result"]["first_failure"],
                "elapsed_seconds": round(time.monotonic() - started, 6),
                "status": "stale_priority_snapshot", "error": "Priority tests changed planned source in snapshot",
                "passed": False,
                "boundary": BOUNDARY}
    try:
        check_plan(root, plan)
        if json.loads(plan_path.read_text()) != plan:
            raise ValueError("Test plan changed during priority stage")
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        return {"schema": SCHEMA, "plan_sha256": plan["plan_sha256"],
                "priority_test_count": priority_count, "snapshot": snapshot, "priority": priority, "full_suite": None,
                "first_failure": priority["result"]["first_failure"] if priority and priority.get("result") else None,
                "elapsed_seconds": round(time.monotonic() - started, 6),
                "status": "stale_after_priority", "error": str(exc), "passed": False,
                "boundary": BOUNDARY}
    full = run_stage(root, plan_path, "full", timeout)
    first = (priority or {}).get("result", {}).get("first_failure") if priority and priority.get("result") else None
    if first is None and full.get("result"):
        observed = full["result"].get("first_failure")
        if observed:
            first = {**observed, "elapsed_seconds": round((priority or {}).get("elapsed_seconds", 0) + observed["elapsed_seconds"], 6)}
    full_result = full.get("result")
    priority_valid = not priority or (priority.get("result") is not None and
                                      priority["result"]["source_unchanged"] and
                                      priority["result"]["ran_ids"] == priority["result"]["planned_ids"] and
                                      priority["result"]["passed"])
    stale = None
    try:
        check_plan(root, plan)
        if json.loads(plan_path.read_text()) != plan:
            raise ValueError("Test plan changed during full-suite stage")
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        stale = str(exc)
    passed = bool(not stale and priority_valid and full_result and full_result["passed"] and
                  full_result["tests_run"] == plan["test_count"])
    return {"schema": SCHEMA, "plan_sha256": plan["plan_sha256"], "priority_test_count": priority_count,
            "snapshot": snapshot,
            "priority": priority, "full_suite": full, "first_failure": first,
            "elapsed_seconds": round(time.monotonic() - started, 6),
            "status": "stale_after_full" if stale else "passed" if passed else "failed", "error": stale,
            "passed": passed,
            "boundary": BOUNDARY}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--worker", choices=("priority", "full"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.repo.resolve(strict=True), json.loads(args.plan.read_text()), args.worker, args.output)
        return
    if args.output.exists() or not args.output.parent.is_dir():
        parser.error("Output must be a new file in an existing directory")
    report = verify(args.repo, args.plan, args.timeout)
    # Link a complete temporary receipt into place without replacing an older one.
    fd, temporary = tempfile.mkstemp(prefix=".stratum-impact-", dir=args.output.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, args.output)
    finally:
        os.unlink(temporary)
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
