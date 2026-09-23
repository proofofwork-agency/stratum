"""Frozen three-arm SSE repair on two externally sourced Go modules."""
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
EXTERNAL = ROOT.parent / "unreal-agent/harness/primitives"
BASE = ROOT / ".stratum/omp-v14-sse-holdout"
INITIAL = BASE / "initial"
HIDDEN = BASE / "hidden"
PROTOCOL = ROOT / "docs/audits/2026-09-23-omp-v14-sse-holdout-protocol.json"
RESULTS = ROOT / "docs/audits/2026-09-23-omp-v14-sse-holdout-results.json"
WRITABLE = ("sse.go", "remote_sse.go")
OBJECTIVE = (
    "Repair SSE handling in sse.go and remote_sse.go. SSEData must ignore one UTF-8 BOM "
    "at the start of a frame, retain data field semantics, and return nil when no data exists. "
    "The framer must recognize a CRLF boundary even when CR and LF arrive in separate chunks, "
    "while preserving strip/pass-through output, offsets, and frame size limits. "
    "Edit only sse.go and remote_sse.go. Public check: go test ./..."
)
SYSTEM = "Fix the stated Go source behavior. Change only sse.go and remote_sse.go. Keep the final answer brief."
TYPES = '''package primitives

type SSEFrameDelimiter uint8

const (
    SSEFrameDelimiterStrip SSEFrameDelimiter = iota
    SSEFrameDelimiterPassThrough
)
'''
HIDDEN_TEST = '''package primitives

import (
    "bytes"
    "testing"
)

func TestHiddenBOMAndNilContract(t *testing.T) {
    if got := SSEData([]byte("\\xef\\xbb\\xbfdata: hello\\r\\n\\r\\n")); !bytes.Equal(got, []byte("hello")) {
        t.Fatalf("BOM data = %q", got)
    }
    if got := SSEData([]byte("\\xef\\xbb\\xbf: comment\\n\\n")); got != nil {
        t.Fatalf("comment data = %q, want nil", got)
    }
}

func TestHiddenSplitCRLFAndOffsets(t *testing.T) {
    for _, delimiter := range []SSEFrameDelimiter{SSEFrameDelimiterStrip, SSEFrameDelimiterPassThrough} {
        f := newRemoteSSEFramer(100, delimiter)
        chunks := [][]byte{[]byte("data: first\\r"), []byte("\\n\\r"), []byte("\\ndata: second\\r\\n\\r"), []byte("\\n")}
        var got []remoteOutputFrame
        for _, chunk := range chunks {
            frames, err := f.append(chunk)
            if err != nil { t.Fatal(err) }
            got = append(got, frames...)
        }
        if delimiter == SSEFrameDelimiterStrip {
            if len(got) != 2 || !bytes.Equal(got[0].data, []byte("data: first")) ||
                !bytes.Equal(got[1].data, []byte("data: second")) ||
                got[0].offset != 0 || got[1].offset != int64(len(got[0].data)) {
                t.Fatalf("strip frames = %#v", got)
            }
        } else {
            var output []byte
            for _, frame := range got {
                if frame.offset != int64(len(output)) { t.Fatalf("offsets = %#v", got) }
                output = append(output, frame.data...)
            }
            if !bytes.Equal(output, []byte("data: first\\r\\n\\r\\ndata: second\\r\\n\\r\\n")) {
                t.Fatalf("pass-through output = %q", output)
            }
        }
    }
}
'''


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def go_test(repo: Path) -> dict:
    run = subprocess.run(["go", "test", "./..."], cwd=repo, capture_output=True, text=True, timeout=60)
    return {"passed": run.returncode == 0, "output": (run.stdout + run.stderr)[-2500:]}


def prepare() -> dict:
    if RESULTS.exists():
        raise RuntimeError("Frozen holdout was already started")
    INITIAL.mkdir(parents=True, exist_ok=True)
    HIDDEN.mkdir(parents=True, exist_ok=True)
    original = {}
    for name in WRITABLE:
        original[name] = (EXTERNAL / name).read_text()
    broken_sse = original["sse.go"].replace(
        'frame = bytes.TrimPrefix(frame, []byte("\\ufeff"))',
        'frame = bytes.TrimPrefix(frame, []byte(" "))',
    )
    broken_framer = original["remote_sse.go"].replace(
        "if encoded[0] == '\\n' {", "if encoded[0] == '\\r' {", 1,
    )
    if broken_sse == original["sse.go"] or broken_framer == original["remote_sse.go"]:
        raise RuntimeError("External source changed; seeded faults absent")
    (INITIAL / "sse.go").write_text(broken_sse)
    (INITIAL / "remote_sse.go").write_text(broken_framer)
    public_sse_tests = (EXTERNAL / "sse_test.go").read_text()
    start = public_sse_tests.index("func TestSSEDataFromRemotePrimitive(")
    end = public_sse_tests.index("func FuzzSSEDataRoundTrip(")
    public_sse_tests = public_sse_tests[:start] + public_sse_tests[end:]
    public_sse_tests = public_sse_tests.replace('\t"net/http"\n\t"net/http/httptest"\n', '')
    (INITIAL / "sse_test.go").write_text(public_sse_tests)
    shutil.copy2(EXTERNAL / "remote_sse_test.go", INITIAL / "remote_sse_test.go")
    (INITIAL / "types.go").write_text(TYPES)
    (INITIAL / "go.mod").write_text("module example.com/stratum-sse-holdout\n\ngo 1.23\n")
    (HIDDEN / "hidden_test.go").write_text(HIDDEN_TEST)
    initial_manifest = manifest(INITIAL)
    original_repo = Path(tempfile.mkdtemp(prefix="stratum-sse-original-"))
    shutil.copytree(INITIAL, original_repo, dirs_exist_ok=True)
    for name in WRITABLE:
        (original_repo / name).write_text(original[name])
    original_public = go_test(original_repo)
    shutil.copy2(HIDDEN / "hidden_test.go", original_repo / "hidden_test.go")
    original_hidden = go_test(original_repo)
    broken_public = go_test(INITIAL)
    broken_repo = Path(tempfile.mkdtemp(prefix="stratum-sse-broken-"))
    shutil.copytree(INITIAL, broken_repo, dirs_exist_ok=True)
    shutil.copy2(HIDDEN / "hidden_test.go", broken_repo / "hidden_test.go")
    broken_hidden = go_test(broken_repo)
    if not (original_public["passed"] and original_hidden["passed"] and
            not broken_public["passed"] and not broken_hidden["passed"]):
        raise RuntimeError(f"Preflight invalid: {original_public} {original_hidden} {broken_public} {broken_hidden}")
    protocol = {
        "schema": 1, "kind": "omp_v14_external_sse_multifile_holdout",
        "runner_sha256": sha(Path(__file__)),
        "external_source_sha256": {name: sha(EXTERNAL / name) for name in WRITABLE},
        "initial_manifest": initial_manifest,
        "hidden_test_sha256": sha(HIDDEN / "hidden_test.go"),
        "objective": OBJECTIVE, "writable": list(WRITABLE),
        "model": "zai/glm-5.3-flash", "thinking": "low",
        "arms": ["omp", "v13c", "v14"],
        "grading": "Public Go suite and separate hidden Go tests; exact original manifest for protected files; source edits only.",
        "preflight": {"original_public": original_public["passed"], "original_hidden": original_hidden["passed"],
                      "broken_public": broken_public["passed"], "broken_hidden": broken_hidden["passed"]},
        "scope": "Two real Unreal Agent SSE modules with two injected regressions; independent of transcript pilot.",
    }
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol:
            raise RuntimeError("Frozen protocol differs")
    else:
        save(PROTOCOL, protocol)
    return protocol


def grade(repo: Path, initial: dict, arm: str) -> dict:
    actual = manifest(repo)
    protected = all(actual.get(name) == digest for name, digest in initial.items() if name not in WRITABLE)
    exact_paths = set(actual) == set(initial)
    public = go_test(repo)
    hidden_repo = Path(tempfile.mkdtemp(prefix=f"stratum-sse-grade-{arm}-"))
    shutil.copytree(repo, hidden_repo, dirs_exist_ok=True)
    shutil.copy2(HIDDEN / "hidden_test.go", hidden_repo / "hidden_test.go")
    hidden = go_test(hidden_repo)
    return {"passed": protected and exact_paths and public["passed"] and hidden["passed"],
            "protected_unchanged": protected, "exact_paths": exact_paths,
            "public": public, "hidden": hidden, "actual_manifest": actual}


def run_arm(arm: str, initial: dict) -> dict:
    repo = Path(tempfile.mkdtemp(prefix=f"stratum-sse-{arm}-"))
    shutil.copytree(INITIAL, repo, dirs_exist_ok=True)
    area = BASE / arm
    area.mkdir(exist_ok=True)
    started = time.monotonic()
    if arm == "omp":
        cmd = ["omp", "--no-extensions", "--no-skills", "--no-rules", "--no-title", "--no-session",
               "--system-prompt", SYSTEM, "--model", "zai/glm-5.3-flash", "--thinking", "low",
               "--mode", "json", "--approval-mode", "yolo", "--max-time", "3m", "-p", OBJECTIVE,
               "--tools", "read,bash,edit,write"]
        run = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=205)
    else:
        script = ROOT / ("stratum/omp_guarded.mjs" if arm == "v13c" else "evals/omp_guarded_v14_multifile_prefetch.mjs")
        request = {"model": "zai/glm-5.3-flash", "prompt": OBJECTIVE,
                   "cwd": str(repo), "writable": list(WRITABLE)}
        run = subprocess.run(["bun", str(script)], cwd=ROOT, input=json.dumps(request),
                             capture_output=True, text=True, timeout=205)
    elapsed = round(time.monotonic() - started, 3)
    (area / "events.jsonl").write_text(run.stdout)
    (area / "stderr.txt").write_text(run.stderr)
    usage, tools, valid = parse_events(run.stdout)
    result = grade(repo, initial, arm)
    return {"arm": arm, "success": run.returncode == 0 and valid and result["passed"],
            "exit_code": run.returncode, "model_valid": valid,
            "usage": usage, "tool_calls": tools, "elapsed_seconds": elapsed,
            "grade": result, "raw": str((area / "events.jsonl").relative_to(ROOT))}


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
