"""Frozen independent historical LSP replay for the v16 development variant."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from evals.omp_external_edit_pair import parse_events

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT.parent / "oh-my-pi"
AREA = ROOT / ".stratum/omp-v16-lsp-refresh-holdout"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-v16-lsp-refresh-holdout-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-v16-lsp-refresh-holdout-results.json"
COMMIT = "39478ba2293d8492172a206d83505da824709e9a"
PATHS = ["packages/coding-agent/src/lsp/client.ts", "packages/coding-agent/src/lsp/tool.ts"]
TEST = "packages/coding-agent/test/tools/lsp-regressions.test.ts"
OBJECTIVE = (
    "Fix code actions after reconciling a changed on-disk document in the LSP tool. "
    "When reconcileFileFromDisk sends a didChange, wait up to the tool timeout for "
    "fresh diagnostics matching that document version before building the code-action "
    "context. Keep the wait best-effort: abort or timeout still allows ordinary actions. "
    "Preserve unchanged and in-flight-write behavior. Edit only client.ts and tool.ts."
)
SYSTEM = "Repair the stated bug in the isolated source snapshot. Change only the named files. No project test runner is installed here. Keep the final answer brief."


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + "\n")


def git_bytes(rev: str, path: str) -> bytes:
    return subprocess.check_output(["git", "show", f"{rev}:{path}"], cwd=EXTERNAL)


def prepare() -> dict:
    if RESULTS.exists():
        raise RuntimeError("Holdout results already exist")
    AREA.mkdir(parents=True, exist_ok=True)
    initial = AREA / "initial"
    initial.mkdir(exist_ok=True)
    before, after = {}, {}
    for path in PATHS:
        data = git_bytes(COMMIT + "^", path)
        target = initial / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        before[path] = sha(data)
        after[path] = sha(git_bytes(COMMIT, path))
    protocol = {"schema": 1, "kind": "independent_historical_lsp_refresh_holdout",
                "commit": COMMIT, "objective": OBJECTIVE, "objective_sha256": sha(OBJECTIVE.encode()),
                "paths": PATHS, "initial_manifest": before, "after_manifest": after,
                "test": TEST, "model": "zai/glm-5.3-flash", "thinking": "low",
                "arms": ["omp", "v13e", "v16"],
                "scripts_sha256": {arm: sha((ROOT / script).read_bytes()) for arm, script in {
                    "v13e": "stratum/omp_guarded.mjs",
                    "v16": "evals/omp_guarded_v16_related_imports.mjs"}.items()},
                "grading": "After-commit historical LSP regression suite with only the candidate source files overlaid; separately report strict original-commit byte equality.",
                "scope": "One newly selected real OMP two-file LSP bugfix, no OMP model arm has seen this selected task in this evaluation."}
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        save(PROTOCOL, protocol)
    return protocol


def archive_after() -> Path:
    repo = AREA / "integration_repo"
    repo.mkdir(exist_ok=True)
    archive = subprocess.Popen(["git", "archive", COMMIT], cwd=EXTERNAL, stdout=subprocess.PIPE)
    unpack = subprocess.run(["tar", "-x", "-C", str(repo)], stdin=archive.stdout, check=True)
    archive.stdout.close()
    if archive.wait():
        raise RuntimeError("git archive failed")
    (repo / "node_modules").symlink_to(EXTERNAL / "node_modules")
    (repo / "packages/natives/native/pi_natives.darwin-arm64.node").symlink_to(
        EXTERNAL / "packages/natives/native/pi_natives.darwin-arm64.node")
    return repo


def test(repo: Path, label: str, candidate: Path | None) -> dict:
    for path in PATHS:
        (repo / path).write_bytes((candidate / path).read_bytes() if candidate else git_bytes(COMMIT, path))
    started = time.monotonic()
    run = subprocess.run(["bun", "test", TEST], cwd=repo, capture_output=True, text=True, timeout=90)
    output = run.stdout + run.stderr
    (AREA / f"{label}-test.log").write_text(output)
    return {"exit_code": run.returncode, "seconds": round(time.monotonic() - started, 3),
            "pass": run.returncode == 0,
            "summary": output[-500:]}


def model(arm: str, protocol: dict) -> dict:
    candidate = AREA / arm
    shutil.copytree(AREA / "initial", candidate)
    started = time.monotonic()
    if arm == "omp":
        cmd = ["omp", "--no-extensions", "--no-skills", "--no-rules", "--no-title", "--no-session",
               "--system-prompt", SYSTEM, "--model", protocol["model"], "--thinking", "low",
               "--mode", "json", "--approval-mode", "yolo", "--max-time", "3m", "-p", OBJECTIVE,
               "--tools", "read,bash,edit,write"]
        run = subprocess.run(cmd, cwd=candidate, capture_output=True, text=True, timeout=205)
    else:
        script = ROOT / ("stratum/omp_guarded.mjs" if arm == "v13e" else "evals/omp_guarded_v16_related_imports.mjs")
        request = {"model": protocol["model"], "prompt": OBJECTIVE,
                   "cwd": str(candidate), "writable": PATHS}
        run = subprocess.run(["bun", str(script)], cwd=ROOT, input=json.dumps(request),
                             capture_output=True, text=True, timeout=205)
    elapsed = round(time.monotonic() - started, 3)
    (AREA / f"{arm}-events.jsonl").write_text(run.stdout)
    (AREA / f"{arm}-stderr.log").write_text(run.stderr)
    usage, tools, valid = parse_events(run.stdout)
    actual = {path: sha((candidate / path).read_bytes()) for path in PATHS}
    return {"arm": arm, "exit_code": run.returncode, "seconds": elapsed,
            "model_valid": valid, "usage": usage, "tool_calls": tools,
            "exact_commit_match": actual == protocol["after_manifest"],
            "actual_manifest": actual, "candidate": str(candidate)}


def main() -> None:
    protocol = prepare()
    repo = archive_after()
    baseline = test(repo, "after-commit-baseline", None)
    initial = test(repo, "pre-fix", AREA / "initial")
    if not baseline["pass"] or initial["pass"]:
        raise RuntimeError("Historical integration preflight did not discriminate")
    result = {"schema": 1, "protocol": str(PROTOCOL.relative_to(ROOT)),
              "preflight": {"after": baseline, "before": initial}, "rows": []}
    save(RESULTS, result)
    for arm in protocol["arms"]:
        print(json.dumps({"start": arm}), flush=True)
        row = model(arm, protocol)
        row["integration"] = test(repo, arm, Path(row["candidate"]))
        result["rows"].append(row)
        save(RESULTS, result)
        print(json.dumps({"end": arm, "tokens": row["usage"]["totalTokens"],
                          "seconds": row["seconds"], "integration": row["integration"]["pass"]}), flush=True)
    test(repo, "restored-after", None)


if __name__ == "__main__":
    main()
