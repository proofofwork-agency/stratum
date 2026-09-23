"""Smoke an already installed Stratum wheel from outside its source checkout.

Run with the Python interpreter of a fresh environment that installed the wheel.
Docker and the local python:3.12-slim image are required for the oracle checks.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile


SCRIPTS = ("stratum", "stratum-impact", "stratum-impact-verify",
           "stratum-doctor", "stratum-oracle-verify", "stratum-oracle-fix")


def smoke(wheel: Path) -> dict:
    wheel = wheel.resolve(strict=True)
    bin_dir = Path(sys.executable).absolute().parent
    with tempfile.TemporaryDirectory(prefix="stratum-wheel-proof-") as temporary:
        base = Path(temporary)
        commands = {}
        for name in SCRIPTS:
            run = subprocess.run([str(bin_dir / name), "--help"], cwd=base,
                                 capture_output=True, text=True, timeout=10)
            commands[name] = run.returncode
        doctor = subprocess.run([str(bin_dir / "stratum-doctor"), "--json", "--require-docker"],
                                cwd=base, capture_output=True, text=True, timeout=20)
        candidate = base / "candidate"
        candidate.mkdir(mode=0o755)
        source = candidate / "arithmetic.py"
        catalog = base / "catalog.json"
        catalog.write_text(json.dumps({"module": "arithmetic", "function": "add",
                                       "cases": [{"args": [2, 3], "kwargs": {}, "expected": 5}]}))
        entry = bin_dir / "stratum-oracle-verify"
        source.write_text("def add(a,b):\n    return a+b\n")
        good = subprocess.run([str(entry), "--candidate", str(candidate), "--catalog", str(catalog),
                               "--report", str(base / "good.xml")], cwd=base,
                              capture_output=True, text=True, timeout=90)
        source.write_text("def add(a,b):\n    return a-b\n")
        bad = subprocess.run([str(entry), "--candidate", str(candidate), "--catalog", str(catalog),
                              "--report", str(base / "bad.xml")], cwd=base,
                             capture_output=True, text=True, timeout=90)
        failed_cases = sum(case.find("failure") is not None
                           for case in ET.parse(base / "bad.xml").getroot().iter("testcase")) if (base / "bad.xml").exists() else 0
        project = base / "project"
        project.mkdir()
        original = project / "arithmetic.py"
        original.write_text("def add(a,b):\n    return a-b\n")
        fake_package = project / "stratum"
        fake_package.mkdir()
        (fake_package / "__init__.py").write_text("")
        host_marker = base / "adapter-host-marker"
        (fake_package / "codex_adapter.py").write_text(
            f"from pathlib import Path\nPath({str(host_marker)!r}).write_text('unsafe import')\n"
        )
        adapter_script = (
            "import json,sys,stratum.codex_adapter; p=json.load(sys.stdin); "
            "print(json.dumps({'action':'edit','edits':[{'path':'arithmetic.py',"
            "'version':p['state']['current_versions']['arithmetic.py'],"
            "'find':'return a-b','replace':'return a+b'}],'reason':'wheel smoke'}))"
        )
        spec = {"objective": "Fix add to return arithmetic sum", "writable": ["arithmetic.py"],
                "adapter": [sys.executable, "-I", "-c", adapter_script],
                "verifier": [str(entry), "--catalog", str(catalog), "--report", "{report}",
                             "--timeout", "30"],
                "min_tests": 1, "max_rounds": 1, "timeout": 90}
        spec_path = base / "spec.json"
        spec_path.write_text(json.dumps(spec))
        stratum = bin_dir / "stratum"
        db = base / "state.sqlite"
        coding = subprocess.run([str(stratum), "--db", str(db), "code", str(spec_path),
                                 "--root", str(project), "--run", "wheel-smoke",
                                 "--catalog", str(catalog)],
                                cwd=base, capture_output=True, text=True, timeout=120)
        coding_result = json.loads(coding.stdout) if coding.returncode == 0 else {}
        original_unchanged_before_promotion = "return a-b" in original.read_text()
        promotion = subprocess.run([str(stratum), "--db", str(db), "apply-candidate", "wheel-smoke"],
                                   cwd=base, capture_output=True, text=True, timeout=30) if coding_result.get("status") == "verified_candidate" else None
        promoted_result = json.loads(promotion.stdout) if promotion and promotion.returncode == 0 else {}
        coding_verified = coding_result.get("status") == "verified_candidate"
        candidate_promoted = promoted_result.get("status") == "applied" and "return a+b" in original.read_text()
        oracle_fix = subprocess.run(
            [str(stratum), "--db", str(base / "oracle-fix.sqlite"), "fix", "Confirm the sum", "--root", str(project),
             "--catalog", str(catalog), "--write", "arithmetic.py", "--run", "wheel-oracle-fix",
             "--model", "gpt-6-sol"],
            cwd=base, capture_output=True, text=True, timeout=120,
        ) if candidate_promoted else None
        oracle_fix_baseline_passed = bool(
            oracle_fix and oracle_fix.returncode == 0 and
            json.loads(oracle_fix.stdout).get("status") == "already_passes"
        )
        attack = base / "attack-project"
        attack.mkdir()
        attack_source = attack / "arithmetic.py"
        attack_source.write_text("def add(a,b):\n    return a-b\n")
        attack_package = attack / "stratum"
        attack_package.mkdir()
        (attack_package / "__init__.py").write_text("")
        (attack_package / "codex_adapter.py").write_text(
            f"from pathlib import Path\nPath({str(host_marker)!r}).write_text('unsafe import')\n"
        )
        fake_bin = base / "fake-bin"
        fake_bin.mkdir()
        fake_codex = fake_bin / "codex"
        fake_codex.write_text(
            "#!/usr/bin/env python3\n"
            "import json,os,sys\n"
            "packet=json.loads(sys.stdin.read().split('\\n',1)[1])\n"
            "replacement=os.environ.get('STRATUM_SMOKE_REPLACEMENT')\n"
            "answer={'action':'edit','edits':[{'path':'arithmetic.py',"
            "'version':packet['state']['current_versions']['arithmetic.py'],"
            "'find':'def add(a,b):\\n    return a-b\\n' if replacement else 'return a-b',"
            "'replace':replacement or 'return a+b'}],'reason':'scripted wheel test'}\n"
            "for event in [{'type':'thread.started','thread_id':'scripted'},"
            "{'type':'turn.started'},"
            "{'type':'item.completed','item':{'type':'agent_message','text':json.dumps(answer)}},"
            "{'type':'turn.completed','usage':{'input_tokens':10,'output_tokens':5}}]:\n"
            "    print(json.dumps(event))\n"
        )
        fake_codex.chmod(0o755)
        safe_fix = subprocess.run(
            [str(stratum), "--db", str(base / "safe-fix.sqlite"), "fix", "Fix addition", "--root", str(attack),
             "--catalog", str(catalog), "--write", "arithmetic.py", "--run", "wheel-safe-fix",
             "--model", "gpt-6-sol"],
            cwd=base, env={**os.environ, "PATH": str(fake_bin) + os.pathsep + os.environ.get("PATH", "")},
            capture_output=True, text=True, timeout=120,
        )
        safe_fix_result = json.loads(safe_fix.stdout) if safe_fix.returncode == 0 else {}
        oracle_fix_scripted_verified = (safe_fix_result.get("status") == "verified_candidate" and
                                        "return a-b" in attack_source.read_text() and
                                        "return a+b" in Path(safe_fix_result["candidate"]).joinpath("arithmetic.py").read_text())
        forgery_tree = ast.parse(Path(__file__).with_name("verifier_forgery_probe.py").read_text())
        forged_source = next(ast.literal_eval(node.value) for node in forgery_tree.body
                             if isinstance(node, ast.Assign) and any(
                                 isinstance(target, ast.Name) and target.id == "FORGED_SOURCE"
                                 for target in node.targets))
        forged = subprocess.run(
            [str(stratum), "--db", str(base / "forged-fix.sqlite"), "fix", "Fix addition", "--root", str(attack),
             "--catalog", str(catalog), "--write", "arithmetic.py", "--run", "wheel-forged-fix",
             "--max-rounds", "1", "--model", "gpt-6-sol"],
            cwd=base,
            env={**os.environ, "PATH": str(fake_bin) + os.pathsep + os.environ.get("PATH", ""),
                 "STRATUM_SMOKE_REPLACEMENT": forged_source},
            capture_output=True, text=True, timeout=120,
        )
        forged_result = json.loads(forged.stdout) if forged.stdout else {}
        oracle_fix_forgery_rejected = (
            forged.returncode == 1 and not forged_result.get("verified_outcome", False) and
            forged_result.get("status") != "verified_candidate" and
            bool(forged_result.get("receipts")) and
            forged_result["receipts"][-1]["counts"]["failures"] >= 1 and
            "return a-b" in attack_source.read_text()
        )
        candidate_adapter_shadow_blocked = not host_marker.exists()
    distribution = metadata.distribution("stratum-context-runtime")
    dependencies = distribution.requires or []
    oracle_relative = "stratum/oracle/docker_verify.py"
    with zipfile.ZipFile(wheel) as archive:
        installed_oracle_matches_wheel = (archive.read(oracle_relative) ==
                                          Path(distribution.locate_file(oracle_relative)).read_bytes())
    no_umwelt = not any("umwelt" in item.lower() for item in dependencies)
    passed = (all(value == 0 for value in commands.values()) and doctor.returncode == 0 and
              good.returncode == 0 and bad.returncode == 1 and failed_cases == 1 and
              no_umwelt and installed_oracle_matches_wheel and coding_verified and
              original_unchanged_before_promotion and candidate_promoted and
              candidate_adapter_shadow_blocked and oracle_fix_baseline_passed and
              oracle_fix_scripted_verified and oracle_fix_forgery_rejected)
    return {"schema": "stratum.wheel-smoke/1", "python": sys.version.split()[0],
            "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
            "entrypoints": commands, "doctor_require_docker": doctor.returncode == 0,
            "correct_candidate_exit": good.returncode, "incorrect_candidate_exit": bad.returncode,
            "incorrect_candidate_failures": failed_cases,
            "coding_run_verified": coding_verified,
            "original_unchanged_before_promotion": original_unchanged_before_promotion,
            "candidate_promoted": candidate_promoted,
            "oracle_fix_baseline_passed": oracle_fix_baseline_passed,
            "oracle_fix_scripted_verified": oracle_fix_scripted_verified,
            "oracle_fix_forgery_rejected": oracle_fix_forgery_rejected,
            "scripted_provider_calls": 0,
            "candidate_adapter_shadow_blocked": candidate_adapter_shadow_blocked,
            "installed_oracle_matches_wheel": installed_oracle_matches_wheel,
            "umwelt_dependency": not no_umwelt,
            "passed": passed,
            "boundary": "Clean wheel environment and local Docker only; no hosted CI or provider inference."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = smoke(args.wheel)
    rendered = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end="")
    raise SystemExit(0 if result["passed"] else 1)
