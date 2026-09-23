"""Frozen paired holdout for path-independent guarded agent instructions."""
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

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT.parent / "oh-my-pi/packages/utils/src"
BASE = ROOT / ".stratum/omp-v15-stable-system-holdout"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-v15-stable-system-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-v15-stable-system-results.json"
PRODUCT = ROOT / "stratum/omp_guarded.mjs"
VARIANT = ROOT / "evals/omp_guarded_v15_stable_system.mjs"
SYSTEM = "Fix the stated source behavior. Change only the named source files. Keep the final answer brief."

TASKS = [
    {
        "id": "own-property-and-enotdir",
        "writable": ("type-guards.ts", "fs-error.ts"),
        "mutations": {
            "type-guards.ts": (
                "const field = Object.getOwnPropertyDescriptor(value, key)?.value;",
                "const field = (value as Record<string, unknown>)[key];",
            ),
            "fs-error.ts": ('err.code === "ENOTDIR"', 'err.code === "EISDIR"'),
        },
        "objective": (
            "Repair type-guards.ts and fs-error.ts. stringProperty must read only an own "
            "string-valued data property, without invoking accessors or accepting inherited "
            "properties. isEnotdir must recognize Error objects with code ENOTDIR, not EISDIR. "
            "Edit only those two files. Public check: bun test public.test.ts."
        ),
        "public": '''import { test, expect } from "bun:test";
import { stringProperty } from "./type-guards.ts";
import { isEnotdir } from "./fs-error.ts";
test("own data properties only", () => {
  let called = 0;
  const object = Object.create({ inherited: "no" });
  Object.defineProperty(object, "secret", { get() { called++; return "wrong"; } });
  object.actual = "yes";
  expect(stringProperty(object, "secret")).toBeUndefined();
  expect(stringProperty(object, "inherited")).toBeUndefined();
  expect(stringProperty(object, "actual")).toBe("yes");
  expect(called).toBe(0);
});
test("ENOTDIR only", () => {
  const error = Object.assign(new Error("not dir"), { code: "ENOTDIR" });
  expect(isEnotdir(error)).toBe(true);
  expect(isEnotdir(Object.assign(new Error("is dir"), { code: "EISDIR" }))).toBe(false);
});
''',
        "hidden": '''import { test, expect } from "bun:test";
import { stringProperty, isRecord, asRecord } from "./type-guards.ts";
import { isEnotdir, isFsError, isEisdir } from "./fs-error.ts";
test("data descriptor and inherited edge cases", () => {
  const base = { name: "base" };
  const item = Object.create(base);
  Object.defineProperty(item, "n", { value: 42 });
  Object.defineProperty(item, "text", { value: "ok" });
  expect(stringProperty(item, "name")).toBeUndefined();
  expect(stringProperty(item, "n")).toBeUndefined();
  expect(stringProperty(item, "text")).toBe("ok");
  expect(isRecord([])).toBe(false);
  expect(asRecord(item)).toBe(item);
});
test("filesystem error contract", () => {
  expect(isEnotdir({ code: "ENOTDIR" })).toBe(false);
  expect(isEnotdir(Object.assign(new Error(), { code: 42 }))).toBe(false);
  expect(isFsError(Object.assign(new Error(), { code: "ENOTDIR" }))).toBe(true);
  expect(isEisdir(Object.assign(new Error(), { code: "EISDIR" }))).toBe(true);
});
''',
    },
    {
        "id": "utf16-and-error-value",
        "writable": ("materialize-string.ts", "type-guards.ts"),
        "mutations": {
            "materialize-string.ts": (
                'Buffer.from(text, "utf16le").toString("utf16le")',
                'Buffer.from(text, "utf8").toString("utf8")',
            ),
            "type-guards.ts": ('new Error(String(value))', 'new Error("unknown")'),
        },
        "objective": (
            "Repair materialize-string.ts and type-guards.ts. materializeString must preserve "
            "every JavaScript UTF-16 code unit, including a lone surrogate. toError must "
            "preserve an existing Error object and use the string form of any other value "
            "as the new Error message. Edit only those two files. Public check: bun test public.test.ts."
        ),
        "public": '''import { test, expect } from "bun:test";
import { materializeString } from "./materialize-string.ts";
import { toError } from "./type-guards.ts";
test("lone surrogate survives", () => {
  expect(materializeString("a\\ud800z")).toBe("a\\ud800z");
});
test("error message and identity", () => {
  const existing = new Error("kept");
  expect(toError(existing)).toBe(existing);
  expect(toError(42).message).toBe("42");
});
''',
        "hidden": '''import { test, expect } from "bun:test";
import { materializeString } from "./materialize-string.ts";
import { toError, isRecord } from "./type-guards.ts";
test("UTF-16 units and ordinary text", () => {
  for (const value of ["", "héllo", "\\udc00", "x\\ud800\\udc00\\ud800y"]) {
    expect(materializeString(value)).toBe(value);
  }
});
test("toError conversion contract", () => {
  const value = { toString() { return "custom"; } };
  expect(toError(value).message).toBe("custom");
  expect(toError(null).message).toBe("null");
  expect(isRecord({})).toBe(true);
});
''',
    },
]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def bun_test(repo: Path, source: str, hidden: bool) -> dict:
    name = "hidden.test.ts" if hidden else "public.test.ts"
    if hidden:
        (repo / name).write_text(source)
    try:
        run = subprocess.run(["bun", "test", name], cwd=repo, capture_output=True,
                             text=True, timeout=30)
        return {"passed": run.returncode == 0, "output": (run.stdout + run.stderr)[-1200:]}
    finally:
        if hidden:
            (repo / name).unlink(missing_ok=True)


def prepare() -> list[dict]:
    if RESULTS.exists():
        raise RuntimeError("Frozen holdout already started")
    metadata = []
    for task in TASKS:
        initial = BASE / task["id"] / "initial"
        initial.mkdir(parents=True, exist_ok=True)
        original = {}
        for name in task["writable"]:
            original[name] = (EXTERNAL / name).read_text()
            find, replace = task["mutations"][name]
            if original[name].count(find) != 1:
                raise RuntimeError(f"External source changed: {name}")
            (initial / name).write_text(original[name].replace(find, replace))
        (initial / "public.test.ts").write_text(task["public"])
        original_repo = Path(tempfile.mkdtemp(prefix="stratum-v15-original-"))
        shutil.copytree(initial, original_repo, dirs_exist_ok=True)
        for name in task["writable"]:
            (original_repo / name).write_text(original[name])
        checks = {"broken_public": bun_test(initial, task["public"], False)["passed"],
                  "broken_hidden": bun_test(initial, task["hidden"], True)["passed"],
                  "original_public": bun_test(original_repo, task["public"], False)["passed"],
                  "original_hidden": bun_test(original_repo, task["hidden"], True)["passed"]}
        if checks != {"broken_public": False, "broken_hidden": False,
                      "original_public": True, "original_hidden": True}:
            raise RuntimeError(f"Invalid preflight for {task['id']}: {checks}")
        metadata.append({"id": task["id"], "writable": list(task["writable"]),
                         "external_sha256": {name: sha((EXTERNAL / name).read_bytes()) for name in task["writable"]},
                         "initial_manifest": manifest(initial),
                         "objective_sha256": sha(task["objective"].encode()),
                         "hidden_test_sha256": sha(task["hidden"].encode()),
                         "checks": checks})
    protocol = {"schema": 1, "kind": "omp_v15_stable_system_external_holdout",
                "runner_sha256": sha(Path(__file__).read_bytes()),
                "product_script_sha256": sha(PRODUCT.read_bytes()),
                "variant_script_sha256": sha(VARIANT.read_bytes()),
                "model": "zai/glm-5.3-flash", "thinking": "low",
                "order": [(TASKS[0]["id"], arm) for arm in ("omp", "v13e", "v15")] +
                         [(TASKS[1]["id"], arm) for arm in ("v15", "omp", "v13e")],
                "tasks": metadata,
                "grading": "Exact protected manifest plus public and hidden Bun checks, all model attempts counted.",
                "scope": "Two previously unused external two-file repairs; targeted stable-system probe, not a global workload."}
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        save(PROTOCOL, protocol)
    return metadata


def run_task(task: dict, meta: dict, arm: str) -> dict:
    initial = BASE / task["id"] / "initial"
    repo = Path(tempfile.mkdtemp(prefix=f"stratum-v15-{task['id']}-{arm}-"))
    shutil.copytree(initial, repo, dirs_exist_ok=True)
    area = BASE / task["id"] / arm
    area.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    if arm == "omp":
        cmd = ["omp", "--no-extensions", "--no-skills", "--no-rules", "--no-title", "--no-session",
               "--system-prompt", SYSTEM, "--model", "zai/glm-5.3-flash", "--thinking", "low",
               "--mode", "json", "--approval-mode", "yolo", "--max-time", "3m", "-p", task["objective"],
               "--tools", "read,bash,edit,write"]
        run = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=205)
    else:
        script = PRODUCT if arm == "v13e" else VARIANT
        request = {"model": "zai/glm-5.3-flash", "prompt": task["objective"],
                   "cwd": str(repo), "writable": list(task["writable"])}
        run = subprocess.run(["bun", str(script)], cwd=ROOT, input=json.dumps(request),
                             capture_output=True, text=True, timeout=205)
    elapsed = round(time.monotonic() - started, 3)
    (area / "events.jsonl").write_text(run.stdout)
    (area / "stderr.txt").write_text(run.stderr)
    usage, tools, valid = parse_events(run.stdout)
    actual = manifest(repo)
    protected = all(actual.get(name) == digest for name, digest in meta["initial_manifest"].items()
                    if name not in task["writable"])
    exact_paths = set(actual) == set(meta["initial_manifest"])
    public = bun_test(repo, task["public"], False)
    hidden = bun_test(repo, task["hidden"], True)
    grade = {"passed": protected and exact_paths and public["passed"] and hidden["passed"],
             "protected_unchanged": protected, "exact_paths": exact_paths,
             "public": public, "hidden": hidden, "actual_manifest": actual}
    return {"task": task["id"], "arm": arm,
            "success": run.returncode == 0 and valid and grade["passed"],
            "exit_code": run.returncode, "model_valid": valid,
            "usage": usage, "tool_calls": tools, "elapsed_seconds": elapsed,
            "grade": grade, "raw": str((area / "events.jsonl").relative_to(ROOT))}


def main() -> None:
    metadata = prepare()
    rows = []
    for task, meta, arms in zip(TASKS, metadata, (("omp", "v13e", "v15"), ("v15", "omp", "v13e"))):
        for arm in arms:
            print(json.dumps({"start": task["id"], "arm": arm}), flush=True)
            row = run_task(task, meta, arm)
            rows.append(row)
            save(RESULTS, {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)), "rows": rows})
            print(json.dumps({"end": task["id"], "arm": arm,
                              "success": row["success"],
                              "tokens": row["usage"]["totalTokens"],
                              "seconds": row["elapsed_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
