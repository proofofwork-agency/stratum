"""Bounded, stateless model turns backed by versioned evidence and a local journal.

No raw transcript is replayed. Commands are operator-configured model adapters,
not model-selected shell actions. An answer with valid citations is not a proof
of answer correctness; the caller must apply a separate outcome verifier.
"""

from __future__ import annotations

import json
from pathlib import Path
import time

from .compiler import Compiler
from .core import StratumError, digest, dump
from .lease import workspace_lease
from .workflow import command


RESPONSE = {
    "format": "Return one JSON object with action; no Markdown.",
    "actions": {
        "research": {"query": "specific next evidence question"},
        "advance": {"query": "next evidence question", "observations": [{"name": "key", "value": "finding", "citations": ["received evidence ref"]}]},
        "remember": {"name": "key", "value": "finding", "citations": ["evidence ref"]},
        "answer": {"answer": "cited answer", "citations": ["evidence ref"]},
        "abstain": {"reason": "missing evidence"},
    },
    "rules": "Advance saves 1..4 findings and changes focus. Names <=80 chars; values <=1000. For observations copy complete source lines, including qualifiers. current_source_excerpt/current_structured_projection is source data, not verified conclusions; other decisions are claims. Cite exact supplied ref IDs without annotations. Avoid unchanged searches; abstain if evidence is insufficient.",
}


class Session:
    def __init__(self, compiler: Compiler):
        self.compiler, self.store = compiler, compiler.store
        self.store.db.execute("""CREATE TABLE IF NOT EXISTS sessions(
            id TEXT PRIMARY KEY, identity TEXT, status TEXT, state TEXT)""")
        self.store.db.commit()

    def run(self, spec: dict, root: Path, session_id: str) -> dict:
        root = root.resolve(strict=True)
        with workspace_lease(root):
            return self._run(spec, root, session_id)

    def _run(self, spec: dict, root: Path, session_id: str) -> dict:
        allowed = {"objective", "scopes", "adapter", "requirements", "max_calls", "budget",
                   "total_input_budget", "max_response_bytes", "timeout", "deadline", "decision_evidence"}
        if set(spec) - allowed:
            raise StratumError("Unknown session setting; unsupported limits must not be silently ignored")
        objective = spec.get("objective")
        scopes = spec.get("scopes")
        argv = spec.get("adapter")
        if (not session_id or not isinstance(objective, str) or not objective.strip()
                or not isinstance(scopes, list) or not scopes or not all(isinstance(s, str) and s for s in scopes)
                or not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv)):
            raise StratumError("Session needs ID, objective, scopes and trusted adapter argv")
        limits = {"max_calls": (8, 1, 100), "budget": (8000, 100, 100000),
                  "total_input_budget": (64000, 100, 10000000), "max_response_bytes": (16000, 100, 1000000),
                  "timeout": (120, 1, 3600), "deadline": (600, 1, 86400)}
        config = {}
        for key, (default, low, high) in limits.items():
            value = spec.get(key, default)
            if type(value) is not int or not low <= value <= high:
                raise StratumError(f"{key} must be an integer in {low}..{high}")
            config[key] = value
        requirements = spec.get("requirements", [])
        if not isinstance(requirements, list) or not all(isinstance(x, str) for x in requirements):
            raise StratumError("Requirements must be a list of strings")
        decision_evidence = spec.get('decision_evidence', self.compiler.decision_evidence)
        if type(decision_evidence) is not bool:
            raise StratumError('decision_evidence must be a boolean')
        identity_fields = {"spec": spec, "root": str(root), "meter": self.compiler.meter.name}
        # Preserve identities of pre-feature sessions with the default policy.
        if decision_evidence:
            identity_fields['decision_evidence'] = True
        identity = digest(dump(identity_fields))
        old = self.store.db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if old:
            if old["identity"] != identity:
                raise StratumError("Session identity cannot change; use a new ID")
            if old["status"] == "calling":
                raise StratumError("Interrupted adapter requires reconciliation; no automatic replay")
            state = json.loads(old["state"])
            if old["status"] != "ready":
                return {**state, "cached_terminal_record": True, "freshness": "historical_run_not_revalidated"}
        else:
            state = {"session": session_id, "status": "ready", "focus": objective, "adapter_invocations": 0,
                     "input_units": 0, "meter": self.compiler.meter.name, "attempts": [], "searches": [],
                     "started_at": time.time(), "verified_outcome": None, "provider_usage": []}
        # The journal can grow, but it never becomes a model prompt. Only bounded
        # typed decisions and explicit step metadata are compiled at the boundary.
        def save(status):
            state["status"] = status
            with self.store.db:
                self.store.db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?,?)",
                                      (session_id, identity, status, dump(state)))

        task = f"session:{session_id}"
        save("ready")
        while state["adapter_invocations"] < config["max_calls"]:
            remaining = config["deadline"] - (time.time() - state["started_at"])
            if remaining <= 0:
                save("deadline_exhausted")
                return state
            try:
                packet = self.compiler.research(
                    state["focus"], scopes, min(config["budget"], config["total_input_budget"] - state["input_units"]),
                    task, requirements, objective=objective,
                    state={"iteration": state["adapter_invocations"] + 1,
                           "remaining_calls": config["max_calls"] - state["adapter_invocations"]},
                    response_schema=RESPONSE, decision_evidence=decision_evidence)
            except (StratumError, OSError) as exc:
                state["error"] = str(exc)
                save("context_unavailable")
                return state
            remaining = config["deadline"] - (time.time() - state["started_at"])
            if remaining <= 0:
                save("deadline_exhausted")
                return state
            # Update freshness before considering repeated research stalled.
            signature = digest(dump([" ".join(state["focus"].casefold().split()), packet["snapshot"]]))
            state["searches"].append(signature)
            state["adapter_invocations"] += 1
            state["input_units"] += packet["stats"]["units"]
            attempt = {"call": state["adapter_invocations"], "request_hash": packet["request_hash"],
                       "input_units": packet["stats"]["units"], "snapshot": packet["snapshot"]}
            state["attempts"].append(attempt)
            state["provider_usage"].append(None)
            save("calling")  # Crash after this point is uncertain, never replayed.
            with self.store.db:
                self.store.ingest("session-audit", f"{session_id}/{attempt['call']}/request", dump(packet), "record")
            try:
                raw = command(argv, root, min(config["timeout"], max(0.001, remaining)), dump(packet["request"]))
                with self.store.db:
                    log_hash = self.store.ingest("session-audit", f"{session_id}/{attempt['call']}/response", dump(raw), "tool")
                attempt.update({"response_log_hash": log_hash, "latency_ms": raw["latency_ms"]})
                if raw["exit_code"] != 0 or raw["timed_out"] or raw["output_limit_exceeded"]:
                    raise StratumError("Model adapter failed; inspect local session-audit receipt")
                if len(raw["stdout"].encode()) > config["max_response_bytes"]:
                    raise StratumError("Adapter response exceeds configured byte cap")
                reply = json.loads(raw["stdout"])
                # A rejected proposal still consumed inference. Preserve trusted
                # adapter-reported usage before validating the model protocol.
                if isinstance(reply, dict):
                    state["provider_usage"][-1] = reply.get("usage")
                if not isinstance(reply, dict) or reply.get("action") not in RESPONSE["actions"]:
                    raise StratumError("Unknown or missing model action")
                action = reply["action"]
                fields = set(RESPONSE["actions"][action])
                if not fields.issubset(reply) or set(reply) - fields - {"action", "usage"}:
                    raise StratumError("Action fields do not match the response protocol")
                for key in fields - {"citations", "observations"}:
                    if not isinstance(reply[key], str) or not reply[key].strip():
                        raise StratumError("Action fields must be nonempty strings")
                citations = reply.get("citations", [])
                valid = {e["ref"] for e in packet["request"]["evidence"]}
                valid.update(ref for d in packet["request"]["decisions"] for ref in d["refs"])
                if (not isinstance(citations, list) or not all(isinstance(r, str) and r in valid for r in citations)
                        or (action in {"answer", "remember"} and not citations)):
                    raise StratumError("Answer/decision requires citations from current evidence or supplied decisions")
                for ref in citations:
                    self.compiler.expand(ref, scopes=scopes)
                attempt["action"] = action
                if action in {"research", "advance"}:
                    if len(reply["query"]) > 16000:
                        raise StratumError("Research query exceeds limit")
                    proposed = digest(dump([" ".join(reply["query"].casefold().split()), packet["snapshot"]]))
                    if proposed in state["searches"]:
                        state["reason"] = "Repeated research on unchanged source snapshot"
                        save("stalled")
                        return state
                    if action == "advance":
                        observations = reply["observations"]
                        if not isinstance(observations, list) or not 1 <= len(observations) <= 4:
                            raise StratumError("Advance requires 1..4 observations")
                        for observation in observations:
                            if not isinstance(observation, dict) or set(observation) != {"name", "value", "citations"}:
                                raise StratumError("Invalid observation fields")
                            if any(not isinstance(observation[k], str) or not observation[k].strip()
                                   or len(observation[k]) > cap for k, cap in (("name", 80), ("value", 1000))):
                                raise StratumError("Observation exceeds bounded state limits")
                            refs = observation["citations"]
                            if (not isinstance(refs, list) or not refs
                                    or not all(isinstance(ref, str) and ref in valid for ref in refs)):
                                raise StratumError("Observation cites evidence not supplied in this request")
                        self.compiler.remember_many(task, observations)
                    state["focus"] = reply["query"]
                elif action == "remember":
                    if len(reply["name"]) > 80 or len(reply["value"]) > 1000:
                        raise StratumError("Decision exceeds bounded state limits")
                    self.compiler.remember(task, reply["name"], reply["value"], citations)
                elif action == "answer":
                    state.update({"answer": reply["answer"], "citations": citations})
                    save("answered_unverified")
                    return state
                else:
                    state["reason"] = reply["reason"]
                    save("abstained")
                    return state
            except (StratumError, OSError, ValueError, TypeError) as exc:
                state["error"] = str(exc)
                save("failed")
                return state
            if state["input_units"] >= config["total_input_budget"]:
                save("input_budget_exhausted")
                return state
            save("ready")
        save("call_budget_exhausted")
        return state
