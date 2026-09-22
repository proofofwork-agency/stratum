import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from stratum.compiler import Compiler
from stratum.core import Meter, StratumError, dump
from stratum.store import Store
from stratum.workflow import Workflow, command
from stratum.lease import workspace_lease


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.store = Store(self.root / "state.sqlite")
        self.compiler = Compiler(self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def source(self, path="auth.py", text="def authenticate(token):\n    return token == 'valid'\n"):
        p = self.repo / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        self.store.index("repo", self.repo)
        return p

    def test_budget_counts_whole_request_and_required_input_cannot_disappear(self):
        self.source()
        packet = self.compiler.research("authenticate token", ["repo"], budget=1500)
        self.assertTrue(packet["request"]["evidence"])
        self.assertEqual(packet["stats"]["units"], len(dump(packet["request"]).encode()))
        self.assertLessEqual(packet["stats"]["units"], 1500)
        with self.assertRaisesRegex(StratumError, "exceed budget"):
            self.compiler.research("authenticate", ["repo"], budget=100, required=["must retain " * 200])

    def test_named_file_beats_shared_field_and_keeps_explicit_comparison(self):
        self.source("invoice_000.txt", "invoice_000 STATUS: APPROVED_000\n" + "background details\n" * 60)
        self.source("invoice_001.txt", "invoice_001 STATUS: APPROVED_001\n" + "background details\n" * 60)
        packet = self.compiler.research("Read invoice_000.txt and report its STATUS value", ["repo"])
        self.assertEqual({e["path"] for e in packet["request"]["evidence"]}, {"invoice_000.txt"})
        self.assertIn("APPROVED_000", dump(packet["request"]["evidence"]))
        packet = self.compiler.research("Compare invoice_000.txt and invoice_001.txt STATUS", ["repo"])
        self.assertEqual({e["path"] for e in packet["request"]["evidence"]}, {"invoice_000.txt", "invoice_001.txt"})

    def test_named_path_is_not_a_substring_match(self):
        self.source("a/config.txt", "STATUS: RIGHT\n")
        self.source("b/config.txt", "STATUS: WRONG\n")
        self.source("a/config.txt.bak", "STATUS: BACKUP\n")
        packet = self.compiler.research("Read ./a/config.txt STATUS", ["repo"])
        self.assertEqual({e["path"] for e in packet["request"]["evidence"]}, {"a/config.txt"})
        packet = self.compiler.research("Read repo/a/config.txt STATUS", ["repo"])
        self.assertEqual({e["path"] for e in packet["request"]["evidence"]}, {"a/config.txt"})

    def test_named_file_bonus_does_not_flatten_chunk_relevance(self):
        for i in range(12):
            self.source(f"invoice_{i:03}.txt", f"invoice_{i:03} STATUS: APPROVED_{i:03}\n" + "background details\n" * 180)
        packet = self.compiler.research("Read invoice_000.txt and report its STATUS value", ["repo"])
        self.assertEqual(len(packet["request"]["evidence"]), 1)
        self.assertEqual(packet["request"]["evidence"][0]["lines"][0], 1)

    def test_decision_batch_rolls_back_records_and_events_on_storage_failure(self):
        self.source()
        ref = self.compiler.research("authenticate", ["repo"])["request"]["evidence"][0]["ref"]
        events_before = self.store.db.execute("SELECT count(*) FROM events").fetchone()[0]
        original = self.store.event
        def reject_second(kind, value):
            if kind == "decision" and value["name"] == "second":
                raise RuntimeError("simulated storage failure")
            return original(kind, value)
        with patch.object(self.store, "event", side_effect=reject_second):
            with self.assertRaisesRegex(RuntimeError, "storage failure"):
                self.compiler.remember_many("atomic", [
                    {"name":"first", "value":"one", "citations":[ref]},
                    {"name":"second", "value":"two", "citations":[ref]}])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM decisions WHERE task='atomic'").fetchone()[0], 0)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM decision_scopes WHERE task='atomic'").fetchone()[0], 0)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM events").fetchone()[0], events_before)

    def test_same_size_timestamp_edit_invalidates_citation_and_decision(self):
        path = self.source(text="def answer():\n    return 'alpha'\n")
        packet = self.compiler.research("answer alpha", ["repo"])
        ref = packet["request"]["evidence"][0]["ref"]
        self.compiler.remember("job", "answer", "alpha", [ref])
        st = path.stat()
        path.write_text("def answer():\n    return 'omega'\n")
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        with self.assertRaisesRegex(StratumError, "stale"):
            self.store.expand(ref)
        packet = self.compiler.research("answer omega", ["repo"], task="job")
        self.assertEqual(packet["request"]["decisions"], [])
        self.assertEqual(packet["request"]["invalidated_decisions"], ["answer"])
        self.assertIn("omega", dump(packet["request"]["evidence"]))

    def test_deletion_invalidates_and_removes_index_results(self):
        p = self.source()
        ref = self.compiler.research("authenticate", ["repo"])["request"]["evidence"][0]["ref"]
        p.unlink()
        self.assertEqual(self.store.index("repo")["removed"], 1)
        self.assertEqual(self.store.search("authenticate", ["repo"]), [])
        with self.assertRaises(StratumError):
            self.store.expand(ref)

    def test_unchanged_index_reuses_chunks_and_reads_bytes_honestly(self):
        self.source()
        old = [r[0] for r in self.store.db.execute("SELECT id FROM chunks")]
        stats = self.store.index("repo")
        self.assertEqual(stats["changed"], 0)
        self.assertGreater(stats["bytes_read"], 0)
        self.assertEqual(old, [r[0] for r in self.store.db.execute("SELECT id FROM chunks")])

    def test_other_scope_and_decisions_do_not_leak(self):
        self.source()
        with self.store.db:
            self.store.ingest("private", "email", "authenticate private-message-777")
        private = self.compiler.research("authenticate", ["private"])
        ref = private["request"]["evidence"][0]["ref"]
        self.compiler.remember("job", "private", "private-message-777", [ref])
        packet = self.compiler.research("authenticate", ["repo"], task="job")
        self.assertNotIn("private-message-777", dump(packet))
        with self.store.db:
            self.store.ingest("private", "email", "deleted details")
        packet = self.compiler.research("authenticate", ["repo"], task="job")
        self.assertNotIn("private", dump(packet))

    def test_warm_research_counts_freshness_bytes_not_just_indexing(self):
        self.source()
        packet = self.compiler.research("authenticate", ["repo"], refresh=False)
        self.assertEqual(packet["stats"]["refresh_bytes_read"], 0)
        self.assertGreater(packet["stats"]["local_bytes_read"], 0)

    def test_concurrent_change_at_compiler_boundary_rejects_packet(self):
        path = self.source()
        original = self.store.fresh
        calls = []
        def changing(row):
            valid = original(row)
            calls.append(row["id"])
            if len(calls) == 1:
                path.write_text("def authenticate(token): return False\n")
            return valid
        with patch.object(self.store, "fresh", side_effect=changing):
            with self.assertRaisesRegex(StratumError, "stale during compilation"):
                self.compiler.research("authenticate", ["repo"], refresh=False)

    def test_large_json_projects_typed_field_without_pretending_to_be_source_lines(self):
        self.source("export.json", json.dumps({"padding": "noise " * 4000, "limits": {"AMBER_LIMIT": 17}}))
        packet = self.compiler.research("AMBER_LIMIT", ["repo"], budget=1800)
        evidence = packet["request"]["evidence"][0]
        self.assertEqual(evidence["locator"]["path"], ["limits", "AMBER_LIMIT"])
        self.assertNotIn("lines", evidence)
        self.assertEqual(json.loads(evidence["text"])["value"], 17)
        self.assertEqual(self.compiler.expand(evidence["ref"])["locator"], evidence["locator"])
        with self.assertRaisesRegex(StratumError, "field path"):
            self.compiler.expand(evidence["ref"], start=1)

    def test_duplicate_json_keys_are_not_silently_projected(self):
        self.source("bad.json", '{"padding":"' + 'x' * 5000 + '","AMBER_LIMIT":17,"AMBER_LIMIT":99}')
        rows = self.store.search("AMBER_LIMIT", ["repo"])
        self.assertTrue(rows)
        self.assertTrue(all(r["locator"] is None for r in rows))

    def test_fts_row_mapping_migration_recovers_and_updates_do_not_leave_ghosts(self):
        self.source(text="def amber(): return 'before'\n")
        with self.store.db:
            # Simulate a crash after migration table creation, before completion.
            self.store.db.execute("DELETE FROM chunk_fts")
            self.store.db.execute("DELETE FROM migrations WHERE name='fts_row_map_v1'")
        path = self.store.path
        self.store.close()
        self.store = Store(path)
        self.compiler = Compiler(self.store)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM chunk_fts").fetchone()[0], 1)
        self.source(text="def violet(): return 'after'\n")
        self.assertEqual(self.store.search("amber", ["repo"]), [])
        self.assertEqual(len(self.store.search("violet", ["repo"])), 1)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM search").fetchone()[0], 1)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM chunk_fts").fetchone()[0], 1)

    def test_scope_cannot_rebind_and_symlink_env_binary_not_ingested(self):
        self.source()
        (self.repo / "outside.py").symlink_to(self.root / "secret.py")
        (self.root / "secret.py").write_text("SECRET_DATA")
        (self.repo / ".env.local").write_text("TOKEN=secret")
        (self.repo / "binary.py").write_bytes(b"x\0y")
        self.store.index("repo")
        paths = [r[0] for r in self.store.db.execute("SELECT uri FROM sources")]
        self.assertEqual(paths, ["auth.py"])
        with self.assertRaisesRegex(StratumError, "roots"):
            self.store.index("repo", self.root)

    def test_memory_survives_restart_but_is_not_a_substitute_for_evidence(self):
        self.source()
        p = self.compiler.research("authenticate", ["repo"])
        ref = p["request"]["evidence"][0]["ref"]
        self.compiler.remember("job", "policy", "valid token", [ref])
        self.store.close()
        self.store = Store(self.root / "state.sqlite")
        self.compiler = Compiler(self.store)
        p = self.compiler.research("authenticate", ["repo"], task="job")
        self.assertEqual(p["request"]["decisions"][0]["value"], "valid token")
        self.assertTrue(p["request"]["evidence"])
        self.assertEqual(p["stats"]["retrieval_model_calls"], 0)
        self.assertIsNone(p["stats"]["billed_cost"])

    def test_documents_and_tool_results_are_queryable_snapshots(self):
        with self.store.db:
            self.store.ingest("support", "ticket:17", "Customer has duplicate invoice INV-72")
            self.store.ingest("support", "tool:invoice-query", "INV-72 status refunded", "tool")
        p = self.compiler.research("INV-72 refunded", ["support"])
        self.assertEqual(len(p["request"]["evidence"]), 2)
        self.assertTrue(all(e["freshness"] == "latest_ingested_snapshot" for e in p["request"]["evidence"]))

    def test_no_evidence_is_unknown_and_expansion_is_bounded(self):
        self.source()
        self.assertEqual(self.compiler.research("nonexistentfluff", ["repo"])["status"], "insufficient_evidence")
        p = self.compiler.research("authenticate", ["repo"])
        ref = p["request"]["evidence"][0]["ref"]
        self.assertIn("def authenticate", self.compiler.expand(ref)["text"])
        with self.assertRaisesRegex(StratumError, "budget"):
            self.compiler.expand(ref, budget=1)
        with self.assertRaises(StratumError):
            self.compiler.expand(ref, start=-3)

    def test_public_inputs_fail_with_domain_errors(self):
        self.source()
        for scopes in ("repo", [{}], []):
            with self.assertRaises(StratumError):
                self.compiler.research("authenticate", scopes)
        with self.assertRaisesRegex(StratumError, "Unknown source scope"):
            self.compiler.research("authenticate", ["misspelled"])
        with self.assertRaises(StratumError):
            self.compiler.expand({"not": "a reference"})

    def test_duplicate_document_text_not_sent_twice(self):
        with self.store.db:
            self.store.ingest("docs", "a", "quartz unique evidence")
            self.store.ingest("docs", "b", "quartz unique evidence")
        p = self.compiler.research("quartz", ["docs"])
        self.assertEqual(len(p["request"]["evidence"]), 1)

    def flow(self, stages, name="flow"):
        return Workflow(self.store, self.compiler).run({"scopes": ["repo"], "stages": stages}, self.repo, name)

    def test_cycle_rejected_before_any_action(self):
        stages = [{"id": "a", "action": "command", "needs": ["b"], "argv": [sys.executable, "-c", "raise Exception()"]},
                  {"id": "b", "action": "research", "needs": ["a"], "query": "token"}]
        with self.assertRaisesRegex(StratumError, "cycle"):
            self.flow(stages)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM stages").fetchone()[0], 0)

    def test_failed_command_blocks_descendants_but_independent_research_runs(self):
        self.source()
        result = self.flow([
            {"id": "bad", "action": "command", "argv": [sys.executable, "-c", "raise SystemExit(3)"]},
            {"id": "child", "action": "research", "needs": ["bad"], "query": "token"},
            {"id": "independent", "action": "research", "query": "token"}])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["stages"]["child"]["status"], "blocked")
        self.assertEqual(result["stages"]["independent"]["status"], "passed")

    def report_stages(self, report, modify=False):
        code = "from pathlib import Path; Path('.stratum').mkdir(exist_ok=True); Path('.stratum/test.xml').write_text(" + repr(report) + ")"
        if modify:
            code += "; Path('auth.py').write_text('changed = True')"
        return [{"id": "verify", "action": "command", "argv": [sys.executable, "-c", code], "junit": ".stratum/test.xml"},
                {"id": "gate", "action": "gate", "receipt": "verify", "needs": ["verify"]}]

    def test_gate_accepts_real_process_receipt_and_rejects_changed_source(self):
        self.source()
        good = "<testsuite><testcase name='one'/></testsuite>"
        self.assertEqual(self.flow(self.report_stages(good))["status"], "passed")
        (self.repo / ".stratum/test.xml").unlink()
        result = self.flow(self.report_stages(good, modify=True), "changed")
        self.assertEqual(result["stages"]["gate"]["status"], "failed")
        self.assertIn("stale", result["stages"]["gate"]["error"])

    def test_gate_rejects_zero_tests_skips_failures_and_old_report(self):
        self.source()
        for i, body in enumerate(["", "<testcase><skipped/></testcase>", "<testcase><failure/></testcase>"]):
            path = self.repo / ".stratum/test.xml"
            if path.exists():
                path.unlink()
            result = self.flow(self.report_stages("<testsuite>" + body + "</testsuite>"), str(i))
            self.assertEqual(result["status"], "failed")
        result = self.flow(self.report_stages("<testsuite><testcase/></testsuite>"), "old")
        self.assertIn("already exists", result["stages"]["verify"]["error"])

    def test_timeout_is_terminal_and_no_repeat_action_on_resume(self):
        self.source()
        raw = command([sys.executable, "-c", "import time; time.sleep(5)"], self.repo, .02)
        self.assertTrue(raw["timed_out"])
        stages = [{"id": "action", "action": "command", "argv": [sys.executable, "-c", "print('ok')"]}]
        self.flow(stages)
        with self.assertRaisesRegex(StratumError, "already attempted"):
            self.flow(stages)

    def test_uncertain_stage_refuses_blind_replay(self):
        self.source()
        with self.store.db:
            self.store.db.execute("INSERT INTO stages VALUES(?,?,?,?,?)", ("flow", "action", "running", "x", "null"))
        with self.assertRaisesRegex(StratumError, "reconciliation"):
            self.flow([{"id": "action", "action": "research", "query": "token"}])

    def test_model_adapter_receives_compiled_request_and_unknown_citation_fails(self):
        self.source()
        code = "import sys,json; p=json.load(sys.stdin); print(json.dumps({'answer': p['objective'], 'citations':[p['evidence'][0]['ref']]}))"
        result = self.flow([{"id": "model", "action": "model", "query": "authenticate", "argv": [sys.executable, "-c", code]}])
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["stages"]["model"]["value"]["adapter_invocations"], 1)
        self.assertIsNone(result["stages"]["model"]["value"]["provider_calls"])
        bad = "import json; print(json.dumps({'answer':'x','citations':['invented']}))"
        result = self.flow([{"id": "model", "action": "model", "query": "authenticate", "argv": [sys.executable, "-c", bad]}], "bad-model")
        self.assertEqual(result["status"], "failed")

    def test_mcp_real_stdio_round_trip_and_invalid_tool_input(self):
        self.source()
        requests = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "stratum_research", "arguments": {"query": "authenticate", "scopes": ["repo"]}}},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "stratum_research", "arguments": {"query": "x", "scopes": []}}},
                    {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": []}]
        proc = subprocess.run([sys.executable, "-m", "stratum", "--db", str(self.store.path), "serve"],
                              input="\n".join(map(dump, requests)) + "\n", capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        replies = [json.loads(s) for s in proc.stdout.splitlines()]
        self.assertFalse(replies[1]["result"]["isError"])
        self.assertIn("authenticate", replies[1]["result"]["content"][0]["text"])
        self.assertTrue(replies[2]["result"]["isError"])
        self.assertIn("error", replies[3])

    def test_workspace_lease_prevents_concurrent_runner(self):
        self.source()
        with workspace_lease(self.repo):
            with self.assertRaisesRegex(StratumError, "workspace lease"):
                self.flow([{"id": "a", "action": "research", "query": "token"}])
        self.assertEqual(self.flow([{"id": "a", "action": "research", "query": "token"}])["status"], "passed")

    def test_index_filter_survives_refresh_and_scope_expansion_is_rejected(self):
        self.source()
        self.source("other.py", "def excluded(): pass\n")
        self.store.index("narrow", self.repo, include=["auth.py"])
        packet = self.compiler.research("authenticate excluded", ["narrow"])
        self.assertTrue(packet["request"]["evidence"])
        self.assertTrue(all(e["path"] == "auth.py" for e in packet["request"]["evidence"]))
        ref = packet["request"]["evidence"][0]["ref"]
        with self.assertRaisesRegex(StratumError, "outside configured scopes"):
            self.compiler.expand(ref, scopes=["repo"])
        with self.assertRaisesRegex(StratumError, "immutable"):
            self.store.index("narrow", self.repo, include=[])


if __name__ == "__main__":
    unittest.main()
