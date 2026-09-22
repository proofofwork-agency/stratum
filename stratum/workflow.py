"""Durable local stage scheduling, bounded commands and evidence-bound checks."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

from .compiler import Compiler
from .core import StratumError, digest, dump
from .store import Store
from .lease import workspace_lease


def command(argv: list[str], cwd: Path, timeout: float, stdin: str | None = None, env: dict | None = None) -> dict:
    """Run trusted operator-configured argv. No shell interpretation or model polling.

    This is process control, not an OS security sandbox. Only owned processes are
    killed on timeout. Large results stay out of model context.
    """
    if not argv or not all(isinstance(a, str) and a for a in argv) or not 0 < timeout <= 3600:
        raise StratumError("Command needs nonempty argv and a timeout up to 3600 seconds")
    started = time.monotonic()
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as inp:
        if stdin is not None:
            inp.write(stdin.encode())
            inp.seek(0)
        proc = subprocess.Popen(argv, cwd=cwd, stdin=inp, stdout=out, stderr=err, env=env, start_new_session=os.name == "posix")
        timed_out = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            if os.name == "posix":
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            proc.wait()
        # Store bounded raw logs. A cap is a failed action, never a passing gate.
        sizes = [f.tell() for f in (out, err)]
        out.seek(0)
        err.seek(0)
        return {"argv": argv, "exit_code": proc.returncode, "timed_out": timed_out,
                "output_limit_exceeded": any(n > 4_000_000 for n in sizes),
                "stdout": out.read(4_000_000).decode(errors="replace"),
                "stderr": err.read(4_000_000).decode(errors="replace"),
                "latency_ms": round((time.monotonic() - started) * 1000, 2)}


def junit(path: Path) -> dict:
    """Count actual testcase elements, never trust a model's 'tests passed' claim."""
    if path.stat().st_size > 4_000_000:
        raise StratumError("JUnit report exceeds 4 MB")
    root = ET.parse(path).getroot()
    cases = list(root.iter("testcase"))
    return {"tests": len(cases), "failures": sum(c.find("failure") is not None for c in cases),
            "errors": sum(c.find("error") is not None for c in cases),
            "skipped": sum(c.find("skipped") is not None for c in cases)}


class Workflow:
    def __init__(self, store: Store, compiler: Compiler):
        self.store, self.compiler = store, compiler

    def run(self, spec: dict, root: Path, run_id: str) -> dict:
        root = root.resolve(strict=True)
        with workspace_lease(root):
            return self._run(spec, root, run_id)

    def _run(self, spec: dict, root: Path, run_id: str) -> dict:
        if not run_id or not isinstance(spec.get("stages"), list) or not spec["stages"]:
            raise StratumError("Workflow requires a run ID and nonempty stages")
        stages = spec["stages"]
        ids = [s.get("id") for s in stages]
        if any(not isinstance(x, str) or not x for x in ids) or len(set(ids)) != len(ids):
            raise StratumError("Stage IDs must be nonempty and unique")
        allowed = {"research", "command", "model", "gate", "remember"}
        pending = {s["id"]: s for s in stages}
        order = []
        # Validate every dependency and cycle before executing anything.
        for s in stages:
            if s.get("action") not in allowed or not set(s.get("needs", [])).issubset(ids):
                raise StratumError("Invalid action or missing dependency")
            if s["action"] == "gate" and (not isinstance(s.get("min_tests", 1), int) or s.get("min_tests", 1) < 1):
                raise StratumError("Verification gates require at least one executed test")
        while pending:
            ready = [s for s in pending.values() if set(s.get("needs", [])).issubset(order)]
            if not ready:
                raise StratumError("Workflow dependency cycle")
            for s in ready:
                order.append(s["id"])
                del pending[s["id"]]
        definition = digest(dump(spec))
        existing = self.store.db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if existing and (existing["definition"] != definition or existing["root"] != str(root)):
            raise StratumError("Run identity is bound to its workflow and root; use a new run ID")
        uncertain = self.store.db.execute("SELECT stage FROM stages WHERE run=? AND status='running'", (run_id,)).fetchall()
        if uncertain:
            raise StratumError("Interrupted stage needs reconciliation before reuse; no automatic replay of uncertain effects")
        with self.store.db:
            self.store.db.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?)", (run_id, definition, "running", str(root)))
        results = {}
        for sid in order:
            s = next(s for s in stages if s["id"] == sid)
            if any(results[d]["status"] != "passed" for d in s.get("needs", [])):
                results[sid] = {"status": "blocked", "reason": "prerequisite failed"}
                with self.store.db:
                    self.store.db.execute("INSERT OR REPLACE INTO stages VALUES(?,?,?,?,?)",
                                          (run_id, sid, "blocked", "", dump(results[sid])))
                continue
            scopes = s.get("scopes", spec.get("scopes", []))
            for scope in scopes:
                if self.store.db.execute("SELECT 1 FROM scopes WHERE name=?", (scope,)).fetchone():
                    self.store.index(scope)
            source_hash = self.store.snapshot(scopes) if scopes else None
            input_hash = digest(dump({"stage": s, "dependencies": {d: results[d] for d in s.get("needs", [])}, "snapshot": source_hash}))
            old = self.store.db.execute("SELECT * FROM stages WHERE run=? AND stage=?", (run_id, sid)).fetchone()
            # Only pure research packets are automatically reusable. Commands and
            # models may have side effects and must not be silently retried/reused.
            if old and old["status"] == "passed" and old["input_hash"] == input_hash and s["action"] == "research":
                results[sid] = json.loads(old["result"])
                continue
            if old and s["action"] in {"command", "model"}:
                raise StratumError(f"Stage {sid} already attempted; start a new run for deliberate execution")
            with self.store.db:
                self.store.db.execute("INSERT OR REPLACE INTO stages VALUES(?,?,?,?,?)", (run_id, sid, "running", input_hash, "null"))
            try:
                value = self.execute(s, scopes, root, run_id, results, source_hash)
                result = {"status": "passed", "value": value, "input_hash": input_hash}
            except (StratumError, OSError, ValueError, subprocess.SubprocessError, ET.ParseError) as exc:
                result = {"status": "failed", "error": str(exc), "input_hash": input_hash}
            with self.store.db:
                self.store.db.execute("UPDATE stages SET status=?,result=? WHERE run=? AND stage=?",
                                      (result["status"], dump(result), run_id, sid))
                self.store.event("stage", {"run": run_id, "stage": sid, "status": result["status"], "input_hash": input_hash})
            results[sid] = result
        status = "passed" if all(r["status"] == "passed" for r in results.values()) else "failed"
        with self.store.db:
            self.store.db.execute("UPDATE runs SET status=? WHERE id=?", (status, run_id))
        return {"run": run_id, "status": status, "stages": results}

    def execute(self, stage: dict, scopes: list[str], root: Path, task: str, results: dict, snapshot: str | None):
        action = stage["action"]
        if action == "research":
            return self.compiler.research(stage["query"], scopes, stage.get("budget", 8000), task,
                                          stage.get("requirements"), refresh=False)
        if action in {"command", "model"}:
            report_path = None
            if "junit" in stage:
                candidate = root / stage["junit"]
                report_path = candidate.resolve()
                if not report_path.is_relative_to(root) or candidate.is_symlink():
                    raise StratumError("JUnit report must be within the workflow root")
                if report_path.exists():
                    raise StratumError("JUnit report already exists; use a new per-run report path")
            packet = None
            if action == "model":
                packet = self.compiler.research(stage["query"], scopes, stage.get("budget", 8000), task,
                                               stage.get("requirements"), refresh=False)
            raw = command(stage["argv"], root, stage.get("timeout", 120), dump(packet["request"]) if packet else None)
            log_uri = f"run:{task}/stage:{stage['id']}"
            with self.store.db:
                h = self.store.ingest("workflow-logs", log_uri, dump(raw), "tool")
            receipt = {"log": log_uri, "log_hash": h, "exit_code": raw["exit_code"],
                       "timed_out": raw["timed_out"], "latency_ms": raw["latency_ms"], "snapshot": snapshot}
            if raw["timed_out"] or raw["output_limit_exceeded"] or raw["exit_code"] != 0:
                raise StratumError(f"Command failed; receipt={dump(receipt)}")
            if action == "model":
                response = json.loads(raw["stdout"])
                if not isinstance(response, dict) or not isinstance(response.get("answer"), str):
                    raise StratumError("Model adapter must return a JSON object with answer:string")
                refs = response.get("citations", [])
                valid = {e["ref"] for e in packet["request"]["evidence"]}
                if not isinstance(refs, list) or not all(isinstance(r, str) and r in valid for r in refs):
                    raise StratumError("Model cited evidence it did not receive")
                for ref in refs:
                    self.store.expand(ref)
                receipt.update({"answer": response["answer"], "citations": refs,
                                "adapter_invocations": 1, "provider_calls": response.get("provider_calls"),
                                "usage": response.get("usage"),
                                "request_hash": packet["request_hash"], "input_units": packet["stats"]["units"]})
            if "junit" in stage:
                candidate = root / stage["junit"]
                if candidate.is_symlink() or candidate.resolve() != report_path:
                    raise StratumError("JUnit report path changed during command execution")
                receipt["junit"] = junit(report_path)
                receipt["report_hash"] = digest(report_path.read_bytes())
            for scope in scopes:
                if self.store.db.execute("SELECT 1 FROM scopes WHERE name=?", (scope,)).fetchone():
                    self.store.index(scope)
            receipt["snapshot_after"] = self.store.snapshot(scopes) if scopes else None
            return receipt
        if action == "gate":
            target = stage["receipt"]
            if target not in stage.get("needs", []):
                raise StratumError("Gate receipt must be an explicit dependency")
            receipt = results[target]["value"]
            if receipt.get("exit_code") != 0 or receipt.get("timed_out"):
                raise StratumError("No successful command receipt")
            counts = receipt.get("junit", {})
            if (counts.get("tests", 0) - counts.get("skipped", 0) < stage.get("min_tests", 1)
                    or counts.get("failures", 0) or counts.get("errors", 0)):
                raise StratumError("Verification failed or had no executed tests")
            if receipt.get("snapshot") != snapshot or receipt.get("snapshot_after") != snapshot:
                raise StratumError("Verification snapshot is stale or changed during execution")
            return {"verified_snapshot": snapshot, "report_hash": receipt["report_hash"], "tests": counts}
        if action == "remember":
            self.compiler.remember(task, stage["name"], stage["value"], stage["refs"])
            return {"recorded": stage["name"]}
        raise StratumError("Unknown action")
