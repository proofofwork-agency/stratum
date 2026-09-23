"""Check local Stratum prerequisites without changing the project or calling a provider."""
from __future__ import annotations

import argparse
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile


SCHEMA = "stratum.doctor/1"


def _python() -> dict:
    version = ".".join(map(str, sys.version_info[:3]))
    return {"name": "python", "required": True, "passed": sys.version_info >= (3, 11),
            "detail": f"Python {version}; requires >=3.11"}


def _fts5() -> dict:
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
            db.execute("INSERT INTO probe(text) VALUES(?)", ("amber token",))
            matches = db.execute("SELECT text FROM probe WHERE probe MATCH ?", ("amber",)).fetchall()
        return {"name": "sqlite_fts5", "required": True, "passed": matches == [("amber token",)],
                "detail": f"SQLite {sqlite3.sqlite_version}; FTS5 create/query probe"}
    except sqlite3.Error as exc:
        return {"name": "sqlite_fts5", "required": True, "passed": False,
                "detail": f"FTS5 probe failed: {exc}"}


def _rg() -> dict:
    executable = shutil.which("rg")
    if executable is None:
        return {"name": "ripgrep", "required": True, "passed": False,
                "detail": "rg not found on PATH"}
    try:
        with tempfile.TemporaryDirectory(prefix="stratum-doctor-rg-") as folder:
            (Path(folder) / "probe.py").write_text("VALUE = 1\n")
            result = subprocess.run([executable, "--files", "-0"], cwd=folder,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5, check=False)
        passed = result.returncode == 0 and result.stdout.split(b"\0") == [b"probe.py", b""]
        return {"name": "ripgrep", "required": True, "passed": passed,
                "detail": "rg --files -0 probe passed" if passed else
                          f"rg --files -0 probe failed (exit {result.returncode})"}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"name": "ripgrep", "required": True, "passed": False,
                "detail": f"rg probe failed: {exc}"}


def _tokens(required: bool) -> dict:
    if importlib.util.find_spec("tiktoken") is None:
        return {"name": "tokenizer", "required": required, "passed": False,
                "detail": "tiktoken unavailable; install stratum-context-runtime[tokens] when using tokenizer budgets"}
    try:
        import tiktoken
        tokens = tiktoken.get_encoding("cl100k_base").encode("doctor")
        return {"name": "tokenizer", "required": required, "passed": bool(tokens),
                "detail": "cl100k_base encode probe passed" if tokens else "Tokenizer returned no tokens"}
    except Exception as exc:
        return {"name": "tokenizer", "required": required, "passed": False,
                "detail": f"Tokenizer probe failed: {type(exc).__name__}: {exc}"}


def _bun(required: bool) -> dict:
    executable = shutil.which("bun")
    if executable is None:
        return {"name": "bun", "required": required, "passed": False,
                "detail": "Bun unavailable; required only for the subscription delegate transport"}
    try:
        result = subprocess.run([executable, "--version"], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=5, check=False)
        version = result.stdout.decode(errors="replace").strip()
        passed = result.returncode == 0 and bool(version)
        return {"name": "bun", "required": required, "passed": passed,
                "detail": f"Bun {version}" if passed else f"bun --version failed (exit {result.returncode})"}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"name": "bun", "required": required, "passed": False,
                "detail": f"Bun probe failed: {exc}"}


def _docker(required: bool) -> dict:
    if not required:
        return {"name": "docker_oracle", "required": False, "passed": False,
                "detail": "not probed; use --require-docker for isolated Python verification"}
    executable = shutil.which("docker")
    if executable is None:
        return {"name": "docker_oracle", "required": True, "passed": False,
                "detail": "Docker unavailable"}
    try:
        daemon = subprocess.run([executable, "info", "--format", "{{.OSType}}"],
                                capture_output=True, timeout=10, check=False)
        image = subprocess.run([executable, "image", "inspect", "python:3.12-slim"],
                               capture_output=True, timeout=10, check=False)
        passed = daemon.returncode == 0 and daemon.stdout.strip() == b"linux" and image.returncode == 0
        return {"name": "docker_oracle", "required": True, "passed": passed,
                "detail": "Linux Docker daemon and local python:3.12-slim image ready" if passed else
                          "Docker daemon or local python:3.12-slim image unavailable"}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"name": "docker_oracle", "required": True, "passed": False,
                "detail": f"Docker probe failed: {exc}"}


def diagnose(*, require_tokens: bool = False, require_bun: bool = False,
             require_docker: bool = False) -> dict:
    checks = [_python(), _fts5(), _rg(), _tokens(require_tokens), _bun(require_bun),
              _docker(require_docker)]
    return {"schema": SCHEMA, "ready": all(item["passed"] for item in checks if item["required"]),
            "checks": checks,
            "boundary": "Local prerequisite probes only; no provider, sandbox or project compatibility certification."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit a machine-readable report")
    parser.add_argument("--require-tokens", action="store_true", help="require the optional tokenizer")
    parser.add_argument("--require-bun", action="store_true", help="require Bun for the subscription delegate")
    parser.add_argument("--require-docker", action="store_true", help="require Docker and local oracle image")
    args = parser.parse_args()
    report = diagnose(require_tokens=args.require_tokens, require_bun=args.require_bun,
                      require_docker=args.require_docker)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for item in report["checks"]:
            state = "OK" if item["passed"] else "FAIL" if item["required"] else "OPTIONAL"
            print(f"{state:8} {item['name']}: {item['detail']}")
        print("READY" if report["ready"] else "NOT READY")
    raise SystemExit(0 if report["ready"] else 1)


if __name__ == "__main__":
    main()
