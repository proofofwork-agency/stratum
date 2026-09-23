"""Paired OMP/installed Stratum holdout on two real OMP utility modules."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from evals.omp_external_edit_pair import parse_events
from evals.persistent_grade import manifest
from stratum.oracle.docker_cases import verify

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT.parent / "oh-my-pi/packages/utils/src"
BASE = ROOT / ".stratum/omp-v13e-multifile-utils-holdout"
INITIAL = BASE / "initial"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-v13e-multifile-utils-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-v13e-multifile-utils-results.json"
WHEEL = ROOT / ".stratum/guarded-wheel-v13e/stratum_context_runtime-0.1.0-py3-none-any.whl"
BIN = ROOT / ".stratum/guarded-wheel-venv-v13e/bin/stratum"
WRITABLE = ("json.ts", "binary.ts")
FILES = (*WRITABLE, "peek-file.ts", "public.test.ts")
OBJECTIVE = (
    "Repair json.ts and binary.ts. stableStringifyJson must recursively sort object keys "
    "while preserving array order. isProbablyBinaryHeader must identify NUL-containing "
    "headers as binary and accept valid UTF-8 text. Preserve the exported APIs and other "
    "behavior. Edit only json.ts and binary.ts. Public check: bun test public.test.ts."
)
SYSTEM = "Fix the stated source behavior. Change only json.ts and binary.ts. Keep the final answer brief."
PUBLIC_TEST = '''import { test, expect } from "bun:test";
import { stableStringifyJson } from "./json.ts";
import { isProbablyBinaryHeader } from "./binary.ts";

test("recursive key ordering", () => {
  expect(stableStringifyJson({ z: 1, a: { y: 2, b: 3 } }))
    .toBe('{"a":{"b":3,"y":2},"z":1}');
});
test("NUL and UTF-8 classification", () => {
  expect(isProbablyBinaryHeader(new Uint8Array([97, 0, 98]))).toBe(true);
  expect(isProbablyBinaryHeader(new TextEncoder().encode("héllo"))).toBe(false);
});
'''
HIDDEN_TEST = '''import { test, expect } from "bun:test";
import { stableStringifyJson, tryParseJson, stringifyJson } from "./json.ts";
import { isProbablyBinaryHeader } from "./binary.ts";

test("nested objects and arrays retain their contract", () => {
  expect(stableStringifyJson([{ q: 1, b: { z: 2, a: 3 } }, { y: 4, x: 5 }]))
    .toBe('[{"b":{"a":3,"z":2},"q":1},{"x":5,"y":4}]');
  expect(tryParseJson("broken")).toBeNull();
  expect(stringifyJson({ value: 9007199254740993n })).toBe('{"value":"9007199254740993"}');
});
test("binary sniff boundary cases", () => {
  expect(isProbablyBinaryHeader(new Uint8Array([0]))).toBe(true);
  expect(isProbablyBinaryHeader(new Uint8Array([65, 66, 0]))).toBe(true);
  expect(isProbablyBinaryHeader(new Uint8Array([0xff]))).toBe(true);
  expect(isProbablyBinaryHeader(new Uint8Array([0xe2, 0x82]))).toBe(false);
  expect(isProbablyBinaryHeader(new Uint8Array())).toBe(false);
});
'''


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def bun_test(repo: Path, hidden: bool = False) -> dict:
    if hidden:
        (repo / "hidden.test.ts").write_text(HIDDEN_TEST)
    try:
        run = subprocess.run(["bun", "test", "hidden.test.ts" if hidden else "public.test.ts"],
                             cwd=repo, capture_output=True, text=True, timeout=30)
        return {"passed": run.returncode == 0, "output": (run.stdout + run.stderr)[-1800:]}
    finally:
        if hidden:
            (repo / "hidden.test.ts").unlink(missing_ok=True)


def prepare() -> dict:
    if RESULTS.exists():
        raise RuntimeError("Frozen holdout already started")
    INITIAL.mkdir(parents=True, exist_ok=True)
    original = {name: (EXTERNAL / name).read_text() for name in (*WRITABLE, "peek-file.ts")}
    bad_json = original["json.ts"].replace("Object.keys(value).sort()", "Object.keys(value).reverse()")
    bad_binary = original["binary.ts"].replace("header.indexOf(0) !== -1", "header.indexOf(0) === -1")
    if bad_json == original["json.ts"] or bad_binary == original["binary.ts"]:
        raise RuntimeError("External source changed; seeded regressions absent")
    (INITIAL / "json.ts").write_text(bad_json)
    (INITIAL / "binary.ts").write_text(bad_binary)
    (INITIAL / "peek-file.ts").write_text(original["peek-file.ts"])
    (INITIAL / "public.test.ts").write_text(PUBLIC_TEST)
    original_repo = Path(tempfile.mkdtemp(prefix="stratum-utils-original-"))
    shutil.copytree(INITIAL, original_repo, dirs_exist_ok=True)
    for name in WRITABLE:
        (original_repo / name).write_text(original[name])
    broken_public = bun_test(INITIAL)
    broken_hidden = bun_test(INITIAL, hidden=True)
    original_public = bun_test(original_repo)
    original_hidden = bun_test(original_repo, hidden=True)
    if not (not broken_public["passed"] and not broken_hidden["passed"] and
            original_public["passed"] and original_hidden["passed"]):
        raise RuntimeError(f"Preflight invalid: {broken_public} {broken_hidden} {original_public} {original_hidden}")
    case = lambda name, file: {"name": name,
                               "argv": ["sh", "-c", f"bun test {file} >/dev/null 2>&1 && printf 'OK\\n'"],
                               "stdin": "", "expected_stdout": "OK\n", "expected_exit": 0}
    public_plan = BASE / "public-plan.json"
    save(public_plan, {"image": "stratum-test-linux:py312-bun",
                       "cases": [case("json_and_binary", "public.test.ts"),
                                 {"name": "binary_nul", "argv": ["bun", "-e", "import {isProbablyBinaryHeader} from './binary.ts'; console.log(isProbablyBinaryHeader(new Uint8Array([0])));"], "stdin": "", "expected_stdout": "true\n", "expected_exit": 0}]})
    protocol = {"schema": 1, "kind": "omp_external_multifile_utils_holdout",
                "runner_sha256": sha(Path(__file__)), "wheel_sha256": sha(WHEEL),
                "external_source_sha256": {name: sha(EXTERNAL / name) for name in WRITABLE},
                "initial_manifest": manifest(INITIAL),
                "hidden_test_sha256": hashlib.sha256(HIDDEN_TEST.encode()).hexdigest(),
                "public_plan_sha256": sha(public_plan),
                "objective": OBJECTIVE, "model": "zai/glm-5.3-flash", "thinking": "low",
                "arms": ["omp", "stratum"],
                "preflight": {"broken_public": False, "broken_hidden": False,
                              "original_public": True, "original_hidden": True},
                "grading": "Public and hidden Bun suites plus exact protected manifest; all model attempts counted.",
                "scope": "Two real OMP utility modules with injected regressions, independent of prior task sets."}
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        save(PROTOCOL, protocol)
    return protocol


def grade(candidate: Path, initial: dict) -> dict:
    actual = manifest(candidate)
    protected = all(actual.get(name) == digest for name, digest in initial.items() if name not in WRITABLE)
    exact_paths = set(actual) == set(initial)
    public = bun_test(candidate)
    hidden = bun_test(candidate, hidden=True)
    return {"passed": protected and exact_paths and public["passed"] and hidden["passed"],
            "protected_unchanged": protected, "exact_paths": exact_paths,
            "public": public, "hidden": hidden, "actual_manifest": actual}


def run_arm(arm: str, initial: dict) -> dict:
    area = BASE / arm
    area.mkdir(exist_ok=True)
    repo = Path(tempfile.mkdtemp(prefix=f"stratum-utils-{arm}-"))
    shutil.copytree(INITIAL, repo, dirs_exist_ok=True)
    started = time.monotonic()
    if arm == "omp":
        cmd = ["omp", "--no-extensions", "--no-skills", "--no-rules", "--no-title", "--no-session",
               "--system-prompt", SYSTEM, "--model", "zai/glm-5.3-flash", "--thinking", "low",
               "--mode", "json", "--approval-mode", "yolo", "--max-time", "3m", "-p", OBJECTIVE,
               "--tools", "read,bash,edit,write"]
        run = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=205)
        (area / "events.jsonl").write_text(run.stdout)
        (area / "stderr.txt").write_text(run.stderr)
        usage, tool_calls, valid = parse_events(run.stdout)
        candidate = repo
        status = "omp_completed" if run.returncode == 0 else "omp_failed"
    else:
        spec = {"objective": OBJECTIVE, "writable": list(WRITABLE),
                "agent_model": "zai/glm-5.3-flash", "timeout": 165,
                "deadline": 390, "max_rounds": 2, "max_model_tokens": 120000}
        save(area / "spec.json", spec)
        cmd = [str(BIN), "--db", str(area / "state.sqlite"), "code", str(area / "spec.json"),
               "--root", str(repo), "--run", "utils-v13e", "--plan", str(BASE / "public-plan.json"),
               "--oracle-timeout", "60"]
        run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=400)
        (area / "stdout.json").write_text(run.stdout)
        (area / "stderr.txt").write_text(run.stderr)
        try:
            state = json.loads(run.stdout)
        except json.JSONDecodeError:
            state = {}
        candidate = Path(state["candidate"]) if state.get("candidate") else repo
        status = state.get("status")
        raw_files = sorted((area / "coding-runs").rglob("agent-events-*.jsonl"))
        usage, tool_calls, valid = parse_events("\n".join(p.read_text() for p in raw_files))
    elapsed = round(time.monotonic() - started, 3)
    result = grade(candidate, initial)
    return {"arm": arm, "success": run.returncode == 0 and valid and result["passed"],
            "exit_code": run.returncode, "status": status, "model_valid": valid,
            "usage": usage, "tool_calls": tool_calls, "elapsed_seconds": elapsed,
            "grade": result}


def main() -> None:
    protocol = prepare()
    rows = []
    for arm in protocol["arms"]:
        print(json.dumps({"start": arm}), flush=True)
        row = run_arm(arm, protocol["initial_manifest"])
        rows.append(row)
        save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
        print(json.dumps({"end": arm, "success": row["success"],
                          "tokens": row["usage"]["totalTokens"],
                          "seconds": row["elapsed_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
