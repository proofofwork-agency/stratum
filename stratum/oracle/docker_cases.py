"""Parent-owned, language-neutral command cases executed in a locked Docker image.

The plan and expectations stay outside the candidate. The container sees only
argv and stdin for each case; its source mount is read-only and has no network.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET

from .docker_verify import _reject_copied_catalog, _strict_json


CHILD = """import json,os,subprocess,sys,time
request=json.load(sys.stdin)
results=[]
deadline=time.monotonic()+request['timeout']
for case in request['cases']:
    remaining=max(0.1,deadline-time.monotonic())
    try:
        run=subprocess.run(case['argv'],input=case['stdin'],capture_output=True,text=True,
                           errors='replace',cwd='/workspace',timeout=remaining,
                           env={'PATH':os.environ.get('PATH',''),'HOME':'/tmp',
                                'BUN_INSTALL_CACHE_DIR':'/tmp','PYTHONDONTWRITEBYTECODE':'1'})
        results.append({'exit':run.returncode,'stdout':run.stdout[:65537],
                        'stderr':run.stderr[:65537],'overflow':len(run.stdout)>65536 or len(run.stderr)>65536})
    except subprocess.TimeoutExpired:
        results.append({'timeout':True})
        break
    except (OSError,ValueError) as exc:
        results.append({'error':type(exc).__name__})
        break
sys.stdout.write(json.dumps(results,ensure_ascii=False))
"""


def load_plan(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
        raise ValueError("Plan must be a regular file of at most 1 MB")
    data = json.loads(path.read_text(), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
    if not isinstance(data, dict) or set(data) != {"image", "cases"}:
        raise ValueError("Plan needs image and cases")
    if not isinstance(data["image"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/@:-]*", data["image"]):
        raise ValueError("Invalid Docker image")
    cases = data["cases"]
    if not isinstance(cases, list) or not 2 <= len(cases) <= 20:
        raise ValueError("Plan needs 2..20 cases")
    names = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"name", "argv", "stdin", "expected_stdout", "expected_exit"}:
            raise ValueError("Each case needs name, argv, stdin, expected_stdout and expected_exit")
        name = case["name"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name) or name in names:
            raise ValueError("Case names must be unique simple identifiers")
        names.add(name)
        argv = case["argv"]
        if not isinstance(argv, list) or not 1 <= len(argv) <= 64 or not all(isinstance(x, str) and 0 < len(x) <= 10000 for x in argv):
            raise ValueError("Case argv is invalid")
        if any(not isinstance(case[key], str) or len(case[key].encode()) > 65536 for key in ("stdin", "expected_stdout")):
            raise ValueError("Case stdin or expectation is invalid")
        if type(case["expected_exit"]) is not int or not 0 <= case["expected_exit"] <= 124:
            raise ValueError("Expected exit must be 0..124")
    _strict_json(data)
    return data


def preflight(root: Path, plan: Path, home: Path) -> tuple[Path, Path, dict]:
    if plan.is_symlink():
        raise ValueError("Plan cannot be a symlink")
    root = root.resolve(strict=True)
    plan = plan.resolve(strict=True)
    if not root.is_dir() or plan.is_relative_to(root):
        raise ValueError("Plan must be outside the project directory")
    data = load_plan(plan)
    docker = shutil.which("docker")
    if not docker or Path(docker).resolve().is_relative_to(root):
        raise ValueError("Trusted Docker executable required before model call")
    home.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    with tempfile.NamedTemporaryFile(mode="w", dir=home, prefix=".stratum-cases-probe-", delete=False) as stream:
        stream.write(token)
        marker = Path(stream.name)
    try:
        marker.chmod(0o644)
        probe = subprocess.run([docker, "run", "--rm", "--pull=never", "--network=none", "--read-only",
                                "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
                                "--mount", f"type=bind,src={marker},dst=/probe,readonly",
                                data["image"], "python", "-I", "-c", "from pathlib import Path; print(Path('/probe').read_text())"],
                               capture_output=True, text=True, timeout=20)
        if probe.returncode or probe.stdout.strip() != token:
            raise ValueError("Docker plan mount preflight failed before model call")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Docker plan mount preflight failed before model call") from exc
    finally:
        marker.unlink(missing_ok=True)
    return root, plan, data


def _docker(candidate: Path, request: dict, image: str, timeout: int) -> list:
    docker = shutil.which("docker")
    if not docker or Path(docker).resolve().is_relative_to(candidate):
        raise RuntimeError("Trusted Docker executable is required")
    if any(char in str(candidate) for char in ",\n\r"):
        raise ValueError("Candidate path cannot be represented as a Docker mount")
    name = "stratum-cases-" + uuid.uuid4().hex
    argv = [docker, "run", "-i", "--rm", "--pull=never", "--name", name, "--log-driver=none",
            "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--pids-limit=64", "--memory=512m", "--cpus=1", "--user=65534:65534",
            "--tmpfs=/tmp:rw,exec,nosuid,size=256m", "--mount", f"type=bind,src={candidate},dst=/workspace,readonly",
            "--workdir=/workspace", "--env=HOME=/tmp", "--env=PYTHONDONTWRITEBYTECODE=1",
            image, "python", "-I", "-B", "-c", CHILD]
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=out, stderr=err, start_new_session=True)
        try:
            proc.communicate(_strict_json(request).encode(), timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise RuntimeError("Candidate test container timed out") from exc
        finally:
            subprocess.run([docker, "rm", "-f", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10, check=False)
        if proc.returncode:
            err.seek(0)
            raise RuntimeError("Candidate test container failed: " + err.read(2000).decode(errors="replace"))
        if out.tell() > 2_000_000:
            raise RuntimeError("Candidate test output exceeds 2 MB")
        out.seek(0)
        results = json.loads(out.read(), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
        if not isinstance(results, list) or len(results) != len(request["cases"]):
            raise RuntimeError("Candidate returned the wrong number of case outcomes")
        return results


def verify(plan: Path, report: Path, candidate: Path, *, timeout: int) -> bool:
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError("Timeout must be 1..3600 seconds")
    if candidate.is_symlink():
        raise ValueError("Candidate directory cannot be a symlink")
    candidate = candidate.resolve(strict=True)
    plan = plan.absolute()
    if not candidate.is_dir() or plan.resolve(strict=True).is_relative_to(candidate):
        raise ValueError("Plan must be outside the candidate directory")
    if report.exists() or report.is_symlink():
        raise ValueError("Report must be new")
    data = load_plan(plan)
    _reject_copied_catalog(candidate, plan)
    request = {"timeout": max(1, timeout - 5),
               "cases": [{"argv": case["argv"], "stdin": case["stdin"]} for case in data["cases"]]}
    actual = _docker(candidate, request, data["image"], timeout)

    def output_preview(value: str) -> str:
        # The candidate controls process output. Keep diagnostics bounded and
        # XML-safe before they can reach the next model prompt.
        safe = "".join(char if char in "\n\t" or ord(char) >= 32 else "?" for char in value)
        encoded = safe.encode("utf-8")[:1200]
        return encoded.decode("utf-8", errors="ignore")

    suite = ET.Element("testsuite", name="stratum-parent-command-cases")
    passed = True
    for case, result in zip(data["cases"], actual):
        entry = ET.SubElement(suite, "testcase", name=case["name"])
        if (not isinstance(result, dict) or set(result) != {"exit", "stdout", "stderr", "overflow"} or
                type(result["exit"]) is not int or not isinstance(result["stdout"], str) or
                not isinstance(result["stderr"], str) or type(result["overflow"]) is not bool or result["overflow"]):
            passed = False
            ET.SubElement(entry, "failure", message="candidate case did not return a bounded result")
        elif result["exit"] != case["expected_exit"] or result["stdout"] != case["expected_stdout"]:
            passed = False
            details = [f"Candidate exit {result['exit']}; output differs from operator expectation."]
            if result["stdout"]:
                details.append("Observed stdout (untrusted): " + output_preview(result["stdout"]))
            if result["stderr"]:
                details.append("Observed stderr (untrusted): " + output_preview(result["stderr"]))
            ET.SubElement(entry, "failure", message="candidate exit or stdout differs from operator expectation").text = "\n".join(details)
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("xb") as stream:
        ET.ElementTree(suite).write(stream, encoding="utf-8", xml_declaration=True)
    return passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=Path.cwd())
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args(argv)
    try:
        passed = verify(args.plan, args.report, args.candidate, timeout=args.timeout)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"oracle failed closed: {exc}", file=sys.stderr)
        return 2
    print("oracle passed" if passed else "oracle failed")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
