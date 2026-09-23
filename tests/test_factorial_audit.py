"""Missing usage and duplicate runs cannot become a complete token claim."""
import json
from pathlib import Path
import tempfile
import unittest

from evals.factorial_audit import audit
from stratum.core import digest, dump


class FactorialAuditTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="stratum-factorial-audit-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        definition = {"tasks": [{"id": "task"}], "arms": ["arm"], "source_hashes": {}}
        self.protocol = {"definition": definition, "definition_hash": digest(dump(definition))}
        self.row = {"task": "task", "arm": "arm", "order_position": 1,
                    "status": "verified_candidate", "success": True, "calls": 1,
                    "usage_receipts": [{"input_tokens": 7, "output_tokens": 3}],
                    "usage": {"input_tokens": 7, "output_tokens": 3, "total_tokens": 10},
                    "elapsed_seconds": 1.5}
        self.write([self.row])

    def write(self, rows):
        (self.root / "protocol.json").write_text(json.dumps(self.protocol))
        (self.root / "results.json").write_text(json.dumps({
            "protocol_hash": self.protocol["definition_hash"], "runs": rows}))
        run = self.root / "task-arm"
        run.mkdir(exist_ok=True)
        (run / "result.json").write_text(json.dumps({"summary": rows[0]}))

    def test_complete_known_usage_is_counted_once(self):
        report = audit(self.root)
        self.assertTrue(report["complete"])
        self.assertTrue(report["reported_usage_complete"])
        self.assertEqual(report["arms"]["arm"]["all_attempt_tokens"], 10)

    def test_missing_receipt_remains_unknown(self):
        self.row["usage_receipts"] = [{"input_tokens": None, "output_tokens": None}]
        self.row["usage"] = {"input_tokens": None, "output_tokens": None, "total_tokens": None}
        self.write([self.row])
        report = audit(self.root)
        self.assertFalse(report["reported_usage_complete"])
        self.assertIsNone(report["arms"]["arm"]["all_attempt_tokens"])
        self.assertEqual(report["arms"]["arm"]["missing_usage_rows"], 1)

    def test_duplicate_or_mismatched_run_is_rejected(self):
        self.write([self.row, self.row])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit(self.root)
        self.write([self.row])
        (self.root / "task-arm" / "result.json").write_text(json.dumps({"summary": {}}))
        with self.assertRaisesRegex(ValueError, "differ"):
            audit(self.root)

    def test_changed_frozen_definition_is_rejected(self):
        self.protocol["definition"]["arms"].append("another-arm")
        self.write([self.row])
        with self.assertRaisesRegex(ValueError, "definition hash"):
            audit(self.root)


if __name__ == "__main__":
    unittest.main()
