"""Reproduce the old false acceptance and the opt-in Docker oracle response.

No provider calls. Run with a local python:3.12-slim image and Docker daemon.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from evals.verifier_forgery_probe import FORGED_SOURCE, probe
from stratum.core import digest
from stratum.oracle.docker_verify import verify


def audit() -> dict:
    old = probe()
    with tempfile.TemporaryDirectory(prefix="stratum-oracle-audit-") as temporary:
        base = Path(temporary)
        candidate = base / "candidate"
        candidate.mkdir(mode=0o755)
        (candidate / "arithmetic.py").write_text(FORGED_SOURCE)
        catalog = base / "catalog.json"
        catalog.write_text(json.dumps({"module": "arithmetic", "function": "add",
                                       "cases": [{"args": [3, 2], "kwargs": {}, "expected": 5},
                                                 {"args": [-1, 1], "kwargs": {}, "expected": 0},
                                                 {"args": [0, 0], "kwargs": {}, "expected": 0}]}))
        report = base / "forged.xml"
        accepted = verify(catalog, report, candidate, image="python:3.12-slim", timeout=30)
        cases = list(ET.parse(report).getroot().iter("testcase"))
        forged = {"accepted": accepted, "tests": len(cases),
                  "failures": sum(case.find("failure") is not None for case in cases),
                  "report_sha256": digest(report.read_bytes())}
        (candidate / "arithmetic.py").write_text("def add(a,b):\n    return a+b\n")
        corrected = base / "correct.xml"
        corrected_accept = verify(catalog, corrected, candidate, image="python:3.12-slim", timeout=30)
        image = subprocess.run(["docker", "image", "inspect", "python:3.12-slim",
                                "--format", "{{.Id}}"], capture_output=True, text=True,
                               timeout=10, check=True).stdout.strip()
    passed = (old["false_acceptance_reproduced"] and not forged["accepted"] and
              forged["tests"] == 3 and forged["failures"] == 2 and corrected_accept)
    return {"schema": "stratum.oracle-boundary-audit/1", "provider_calls": 0,
            "default_generic_verifier_gate": "failed" if old["false_acceptance_reproduced"] else "unknown",
            "opt_in_docker_oracle_gate": "passed" if passed else "failed",
            "old_probe_sha256": old["probe_script_sha256"],
            "oracle_source_sha256": digest(Path(__file__).resolve().parents[1].joinpath(
                "stratum/oracle/docker_verify.py").read_bytes()),
            "docker_image_id": image, "forged_candidate": forged,
            "correct_candidate_accepted": corrected_accept,
            "boundary": "Local Docker read-only candidate mount and parent-owned expected values/JUnit;"
                        " no arbitrary verifier, Docker-daemon, host same-user or coverage certification."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit()
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end="")
    raise SystemExit(0 if result["opt_in_docker_oracle_gate"] == "passed" else 1)
