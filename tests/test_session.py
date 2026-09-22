import json
from pathlib import Path
import sys
import tempfile
import unittest

from stratum.compiler import Compiler
from stratum.core import StratumError, dump
from stratum.session import Session
from stratum.store import Store


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        (self.repo / "invoices.txt").write_text("Invoice amber received.\nInvoice violet refunded.\n")
        self.store = Store(self.root / "ledger.sqlite")
        self.store.index("support", self.repo)
        self.session = Session(Compiler(self.store))

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def spec(self, code, **kwargs):
        return {"objective": "Invoice amber", "scopes": ["support"],
                "adapter": [sys.executable, "-c", "import json,sys; p=json.load(sys.stdin); " + code], **kwargs}

    def test_four_turns_recompile_no_raw_replay_and_retain_original_objective(self):
        code = """
i=p['state']['iteration']
r=p['evidence'][0]['ref']
if i == 1: out={'action':'remember','name':'amber','value':'received','citations':[r], 'usage':{'debug':'DO_NOT_REPLAY' * 100}}
elif i == 2: out={'action':'research','query':'Invoice violet'}
elif i == 3: out={'action':'remember','name':'violet','value':'refunded','citations':[r]}
else: out={'action':'answer','answer':'Amber received; violet refunded.','citations':[r]}
print(json.dumps(out))
"""
        spec = self.spec(code, requirements=["Distinguish invoice IDs"])
        result = self.session.run(spec, self.repo, "job")
        self.assertEqual(result["status"], "answered_unverified")
        self.assertEqual(result["adapter_invocations"], 4)
        self.assertIsNone(result["verified_outcome"])
        self.assertEqual(len(result["provider_usage"]), 4)
        self.assertIsNone(result["provider_usage"][-1])
        rows = self.store.db.execute("SELECT b.text FROM sources s JOIN blobs b ON b.hash=s.hash WHERE s.scope='session-audit' AND s.uri LIKE '%/request' ORDER BY s.uri").fetchall()
        packets = [json.loads(r[0]) for r in rows]
        for packet in packets:
            request = packet["request"]
            self.assertEqual(request["objective"], "Invoice amber")
            self.assertEqual(request["requirements"], ["Distinguish invoice IDs"])
            self.assertNotIn("DO_NOT_REPLAY", dump(request))
            self.assertLessEqual(len(dump(request).encode()), 8000)
            self.assertNotIn("attempts", request)
        self.assertEqual(packets[-1]["request"]["research_focus"], "Invoice violet")
        self.assertEqual(len(packets[-1]["request"]["decisions"]), 2)
        self.assertEqual(result["input_units"], sum(p["stats"]["units"] for p in packets))
        cached = self.session.run(spec, self.repo, "job")
        self.assertTrue(cached["cached_terminal_record"])
        self.assertEqual(cached["adapter_invocations"], 4)
        self.assertEqual(cached["freshness"], "historical_run_not_revalidated")

    def test_repeat_search_stops_and_does_not_consume_second_call(self):
        result = self.session.run(self.spec("print(json.dumps({'action':'research','query':p['objective']}))"), self.repo, "repeat")
        self.assertEqual(result["status"], "stalled")
        self.assertEqual(result["adapter_invocations"], 1)

    def test_case_whitespace_search_cycle_stops_before_second_call(self):
        result = self.session.run(self.spec("print(json.dumps({'action':'research','query':'  INVOICE   AMBER  '}))"), self.repo, "normalized")
        self.assertEqual(result["status"], "stalled")
        self.assertEqual(result["adapter_invocations"], 1)

    def test_advance_carries_cited_finding_between_files_in_two_calls(self):
        (self.repo / "alpha.txt").write_text("STATUS: AMBER. Next source: beta.txt\n")
        (self.repo / "beta.txt").write_text("STATUS: VIOLET\n")
        code = """
if not p['decisions']:
    assert {e['path'] for e in p['evidence']} == {'alpha.txt'}
    out={'action':'advance','query':'Read beta.txt STATUS','observations':[{'name':'alpha','value':'STATUS: AMBER','citations':[p['evidence'][0]['ref']]}]}
else:
    assert {e['path'] for e in p['evidence']} == {'beta.txt'}
    assert p['decisions'][0]['value'] == 'STATUS: AMBER'
    out={'action':'answer','answer':'AMBER versus VIOLET','citations':p['decisions'][0]['refs']+[p['evidence'][0]['ref']]}
print(json.dumps(out))
"""
        result = self.session.run(self.spec(code, objective="Read alpha.txt STATUS then follow its next-source link and compare"), self.repo, "advance")
        self.assertEqual(result["status"], "answered_unverified", result)
        self.assertEqual(result["adapter_invocations"], 2)
        self.assertEqual(len(set(result["citations"])), 2)
        enabled = code.replace("assert p['decisions'][0]['value'] == 'STATUS: AMBER'", "assert 'STATUS: AMBER' in p['decision_evidence'][0]['text']")
        result = self.session.run(self.spec(enabled, objective="Read alpha.txt STATUS then follow its next-source link and compare", decision_evidence=True), self.repo, "advance-with-quotes")
        self.assertEqual(result['status'], 'answered_unverified', result)
        with self.assertRaisesRegex(StratumError, 'boolean'):
            self.session.run(self.spec(code, decision_evidence='false'), self.repo, 'bad-policy')

    def test_advance_rejects_whole_invalid_batch_without_partial_decisions(self):
        for index, bad in enumerate([
            "{'name':'bad','value':'invented','citations':['invented']}",
            "{'name':'good','value':'duplicate','citations':[r]}",
            "{'name':'bad','value':'x'*1001,'citations':[r]}",
            "{'name':'bad','value':'value','citations':[r], 'shell':'false'}",
        ]):
            code = "r=p['evidence'][0]['ref']; print(json.dumps({'action':'advance','query':'Invoice violet','observations':[{'name':'good','value':'received','citations':[r]}," + bad + "]}))"
            sid = f"invalid-advance-{index}"
            result = self.session.run(self.spec(code), self.repo, sid)
            self.assertEqual(result["status"], "failed", result)
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM decisions WHERE task=?", (f"session:{sid}",)).fetchone()[0], 0)

    def test_changed_carried_decision_during_answer_is_rejected(self):
        (self.repo / "alpha.txt").write_text("STATUS: AMBER. Next source: beta.txt\n")
        (self.repo / "beta.txt").write_text("STATUS: VIOLET\n")
        code = """
if not p['decisions']:
    out={'action':'advance','query':'Read beta.txt STATUS','observations':[{'name':'alpha','value':'STATUS: AMBER','citations':[p['evidence'][0]['ref']]}]}
else:
    from pathlib import Path
    Path('alpha.txt').write_text('STATUS: CHANGED')
    out={'action':'answer','answer':'AMBER versus VIOLET','citations':p['decisions'][0]['refs']}
print(json.dumps(out))
"""
        result = self.session.run(self.spec(code, objective="Read alpha.txt STATUS"), self.repo, "stale-memory")
        self.assertEqual(result["status"], "failed", result)
        self.assertIn("stale", result["error"])

    def test_out_of_scope_recorded_decision_cannot_be_cited(self):
        self.store.ingest("private", "private.txt", "Private status")
        ref = self.store.search("status", ["private"])[0]["id"]
        self.session.compiler.remember("session:scope-memory", "private", "Private status", [ref])
        code = "assert not p['decisions']; print(json.dumps({'action':'answer','answer':'Private status','citations':[" + repr(ref) + "]}))"
        result = self.session.run(self.spec(code), self.repo, "scope-memory")
        self.assertEqual(result["status"], "failed", result)

    def test_call_and_input_limits_stop_before_excess_work(self):
        code = "print(json.dumps({'action':'remember','name':'observation','value':'received','citations':[p['evidence'][0]['ref']]}))"
        result = self.session.run(self.spec(code, max_calls=1), self.repo, "calls")
        self.assertEqual(result["status"], "call_budget_exhausted")
        result = self.session.run(self.spec(code, total_input_budget=100), self.repo, "input")
        self.assertEqual(result["status"], "context_unavailable")
        self.assertEqual(result["adapter_invocations"], 0)

    def test_empty_evidence_abstention_and_fabricated_refs(self):
        result = self.session.run(self.spec("print(json.dumps({'action':'abstain','reason':'No matching invoice'}))", objective="unmatchedquartz"), self.repo, "none")
        self.assertEqual(result["status"], "abstained")
        result = self.session.run(self.spec("print(json.dumps({'action':'answer','answer':'yes','citations':['invented']}))"), self.repo, "bad")
        self.assertEqual(result["status"], "failed")

    def test_rejected_citation_keeps_reported_usage_and_is_not_silently_repaired(self):
        code = "print(json.dumps({'action':'answer','answer':'received','citations':[p['evidence'][0]['ref']+' (support/invoices.txt, lines 1-2)'],'usage':{'input_tokens':123,'output_tokens':45}}))"
        result = self.session.run(self.spec(code), self.repo, "usage-invalid-citation")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["provider_usage"], [{"input_tokens":123,"output_tokens":45}])
        result = self.session.run(self.spec("print('not JSON')"), self.repo, "unknown-usage")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["provider_usage"], [None])

    def test_model_cannot_choose_shell_actions_or_sneak_extra_fields(self):
        for i, reply in enumerate([{"action": "command", "argv": ["false"]},
                                   {"action": "abstain", "reason": "unknown", "shell": "false"}]):
            result = self.session.run(self.spec(f"print({dump(reply)!r})"), self.repo, f"unsafe-{i}")
            self.assertEqual(result["status"], "failed")

    def test_changed_evidence_during_call_invalidates_answer(self):
        code = "from pathlib import Path; Path('invoices.txt').write_text('Invoice amber changed'); print(json.dumps({'action':'answer','answer':'received','citations':[p['evidence'][0]['ref']]}))"
        result = self.session.run(self.spec(code), self.repo, "mutated")
        self.assertEqual(result["status"], "failed")
        self.assertIn("stale", result["error"])

    def test_uncertain_adapter_requires_reconciliation_and_identity_cannot_change(self):
        spec = self.spec("print(json.dumps({'action':'abstain','reason':'done'}))")
        self.session.run(spec, self.repo, "job")
        with self.store.db:
            self.store.db.execute("UPDATE sessions SET status='calling' WHERE id='job'")
        with self.assertRaisesRegex(StratumError, "reconciliation"):
            self.session.run(spec, self.repo, "job")
        with self.assertRaisesRegex(StratumError, "identity"):
            self.session.run({**spec, "objective": "changed"}, self.repo, "job")

    def test_whole_response_cap_is_not_a_provider_token_claim(self):
        code = "print(json.dumps({'action':'abstain','reason':'x'*1000}))"
        result = self.session.run(self.spec(code, max_response_bytes=100), self.repo, "huge")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["adapter_invocations"], 1)


if __name__ == "__main__":
    unittest.main()
