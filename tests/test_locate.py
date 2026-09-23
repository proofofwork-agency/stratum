import tempfile
import unittest
from pathlib import Path

from stratum.core import StratumError
from stratum.locate import discover, locate, prefetch
from stratum.store import Store


class LocateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "sample.py").write_text(
            "from helper import some_value\n"
            "# system prompt helper\n"
            "def unrelated():\n    return None\n"
            "def match_source_value(x):\n    return x\n"
            "EVENT = 'context_with_system'\n"
        )
        (self.root / "helper.py").write_text("some_value = 42\n")
        self.store = Store(self.root / "db.sqlite")
        self.addCleanup(self.store.close)
        self.store.index("sample", self.root)

    def test_literal_prefers_declaration_and_checks_freshness(self):
        result = locate(self.store, "sample", "sample.py", "match_source_value")
        self.assertEqual(result["matches"], 1)
        self.assertIn("def match_source_value", result["evidence"][0]["text"])
        (self.root / "sample.py").write_text("changed\n")
        with self.assertRaisesRegex(StratumError, "changed"):
            locate(self.store, "sample", "sample.py", "changed")

    def test_path_scope_and_budget_boundaries(self):
        with self.assertRaises(StratumError):
            locate(self.store, "sample", "../sample.py", "EVENT")
        with self.assertRaises(StratumError):
            locate(self.store, "other", "sample.py", "EVENT")
        result = locate(self.store, "sample", "sample.py", "EVENT", budget=1)
        self.assertFalse(result["evidence"])
        self.assertTrue(result["truncated"])

    def test_prefetch_and_declaration_discovery(self):
        result = prefetch(self.store, "sample", "sample.py", "Which event is context with system?")
        self.assertTrue(any("context_with_system" in e["text"] for e in result["evidence"]))
        found = discover(self.store, "sample", "Which file defines match_source_value?")
        self.assertEqual([e["path"] for e in found["evidence"]], ["sample.py"])

    def test_bundle_contains_entry_and_direct_import(self):
        from stratum.locate import bundle
        result = bundle(self.store, "sample", "sample.py", budget=3500)
        self.assertEqual([e["path"] for e in result["evidence"]], ["sample.py", "helper.py"])
        self.assertEqual(result["neighbors"], ["helper.py", "sample.py"])


if __name__ == "__main__":
    unittest.main()
