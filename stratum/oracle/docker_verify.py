"""Verify JSON-callable Python functions with a parent-owned oracle and Docker.

The catalog and verdict stay on the host. Only candidate files (read-only) and
test inputs enter the container. This is an opt-in verifier for pure functions,
not a general replacement for arbitrary JUnit verifier commands.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET


CHILD = """import importlib, json, sys
request = json.load(sys.stdin)
values = []
try:
    module = importlib.import_module(request['module'])
    function = getattr(module, request['function'])
except BaseException as exc:
    values = [{'ok': False, 'error': type(exc).__name__} for _ in request['cases']]
else:
    for case in request['cases']:
        try:
            value = function(*case['args'], **case['kwargs'])
            json.dumps(value, allow_nan=False)
            values.append({'ok': True, 'value': value})
        except BaseException as exc:
            values.append({'ok': False, 'error': type(exc).__name__})
sys.stdout.write(json.dumps(values, allow_nan=False))
"""


def _strict_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _catalog(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
        raise ValueError("Catalog must be a regular file of at most 1 MB")
    data = json.loads(path.read_text(), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
    if not isinstance(data, dict) or set(data) != {"module", "function", "cases"}:
        raise ValueError("Catalog needs module, function and cases")
    for name in ("module", "function"):
        value = data[name]
        if not isinstance(value, str) or not value.isidentifier() or value.startswith("_"):
            raise ValueError(f"Invalid {name}")
    cases = data["cases"]
    if not isinstance(cases, list) or not 1 <= len(cases) <= 100:
        raise ValueError("Catalog needs 1..100 cases")
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"args", "kwargs", "expected"}:
            raise ValueError("Each case needs args, kwargs and expected")
        if not isinstance(case["args"], list) or not isinstance(case["kwargs"], dict):
            raise ValueError("Case args and kwargs have invalid shapes")
        if not all(isinstance(key, str) for key in case["kwargs"]):
            raise ValueError("Case keyword names must be strings")
    _strict_json(data)
    return data


def _reject_copied_catalog(candidate: Path, catalog: Path) -> None:
    """Catch an accidental catalog copy in the candidate's visible tree.

    This detects identical bytes, not a source file that embeds or reconstructs
    expected values. Catalog ownership and placement remain operator duties.
    """
    expected = hashlib.sha256(catalog.read_bytes()).digest()
    entries = 0
    for base, dirs, files in os.walk(candidate, followlinks=False):
        dirs.sort()
        files.sort()
        for name in [*dirs, *files]:
            path = Path(base) / name
            entries += 1
            if entries > 10_000 or path.is_symlink():
                raise ValueError("Candidate contains too many entries or a symlink")
        for name in files:
            path = Path(base) / name
            size = path.stat().st_size
            if not path.is_file():
                raise ValueError("Candidate contains a nonregular file")
            if size == catalog.stat().st_size and hashlib.sha256(path.read_bytes()).digest() == expected:
                raise ValueError("Operator catalog is copied into the candidate")


def _docker(candidate: Path, request: dict, image: str, timeout: int) -> list:
    docker_path = shutil.which("docker")
    if docker_path is None or Path(docker_path).resolve().is_relative_to(candidate):
        raise RuntimeError("A trusted Docker executable outside the candidate is required")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/@:-]*", image):
        raise ValueError("Invalid Docker image name")
    if any(char in str(candidate) for char in ",\n\r"):
        raise ValueError("Candidate path cannot be represented safely as a Docker mount")
    name = "stratum-oracle-" + uuid.uuid4().hex
    argv = [docker_path, "run", "-i", "--rm", "--pull=never", "--name", name,
            "--log-driver=none",
            "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pids-limit=64",
            "--memory=256m", "--cpus=1", "--user=65534:65534",
            "--tmpfs=/tmp:rw,noexec,nosuid,size=16m",
            "--mount", f"type=bind,src={candidate},dst=/workspace,readonly",
            "--workdir=/workspace", "--env=PYTHONDONTWRITEBYTECODE=1",
            image, "python", "-I", "-B", "-c", "import sys; sys.path.insert(0, '/workspace'); " + CHILD]
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        def cap_output_files():
            resource.setrlimit(resource.RLIMIT_FSIZE, (1_000_000, 1_000_000))

        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=out, stderr=err,
                                start_new_session=True, preexec_fn=cap_output_files)
        try:
            proc.communicate(_strict_json(request).encode(), timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            if os.name == "posix":
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            proc.wait()
            raise RuntimeError("Candidate timed out") from exc
        finally:
            # A killed Docker client can leave a container running. This cleanup
            # owns only the unique container name created above.
            subprocess.run([docker_path, "rm", "-f", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10, check=False)
        if proc.returncode:
            err.seek(0)
            raise RuntimeError("Candidate container failed: " + err.read(2000).decode(errors="replace"))
        if out.tell() > 1_000_000:
            raise RuntimeError("Candidate output exceeds 1 MB")
        out.seek(0)
        try:
            result = json.loads(out.read(), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
        except (ValueError, UnicodeDecodeError) as exc:
            raise RuntimeError("Candidate returned invalid JSON") from exc
        if not isinstance(result, list) or len(result) != len(request["cases"]):
            raise RuntimeError("Candidate returned the wrong number of results")
        for item in result:
            if (not isinstance(item, dict) or type(item.get("ok")) is not bool or
                    set(item) != ({"ok", "value"} if item["ok"] else {"ok", "error"}) or
                    (not item["ok"] and not isinstance(item["error"], str))):
                raise RuntimeError("Candidate returned an invalid result envelope")
        return result


def verify(catalog: Path, report: Path, candidate: Path, *, image: str, timeout: int) -> bool:
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("Timeout must be 1..3600 seconds")
    if candidate.is_symlink():
        raise ValueError("Candidate directory cannot be a symlink")
    candidate = candidate.resolve(strict=True)
    catalog = catalog.absolute()
    if not candidate.is_dir() or catalog.resolve(strict=True).is_relative_to(candidate):
        raise ValueError("Catalog must be outside the candidate directory")
    if report.exists() or report.is_symlink():
        raise ValueError("Report must be new")
    data = _catalog(catalog)
    _reject_copied_catalog(candidate, catalog)
    request = {"module": data["module"], "function": data["function"],
               "cases": [{"args": case["args"], "kwargs": case["kwargs"]} for case in data["cases"]]}
    actual = _docker(candidate, request, image, timeout)
    suite = ET.Element("testsuite", name="stratum-parent-oracle")
    passed = True
    for index, (case, outcome) in enumerate(zip(data["cases"], actual)):
        entry = ET.SubElement(suite, "testcase", name=f"case_{index}")
        if not outcome["ok"]:
            passed = False
            ET.SubElement(entry, "failure", message="candidate raised " + outcome["error"][:80])
        elif _strict_json(outcome["value"]) != _strict_json(case["expected"]):
            passed = False
            ET.SubElement(entry, "failure", message="candidate result differs from operator expectation")
    report.parent.mkdir(parents=True, exist_ok=True)
    # Report bytes are created after candidate execution by this host process.
    with report.open("xb") as stream:
        ET.ElementTree(suite).write(stream, encoding="utf-8", xml_declaration=True)
    return passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=Path.cwd())
    parser.add_argument("--image", default="python:3.12-slim")
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= 3600:
        parser.error("timeout must be 1..3600 seconds")
    started = time.monotonic()
    try:
        passed = verify(args.catalog, args.report, args.candidate, image=args.image, timeout=args.timeout)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"oracle failed closed: {exc}", file=sys.stderr)
        return 2
    print(f"oracle {'passed' if passed else 'failed'} in {time.monotonic() - started:.2f}s")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
