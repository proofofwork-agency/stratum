"""Shadow verification must keep unknown tests in the decisive full run."""
import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4
from unittest.mock import patch

from stratum.impact.plan import build_plan
from stratum.impact.verify import copy_priority_snapshot, verify


class ImpactVerifyTest(unittest.TestCase):
    def fixture(self, priority_body: str, unknown_body: str):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        tests = root / "tests"
        tests.mkdir()
        tag = uuid4().hex
        module = f"fixture_{tag}"
        (root / f"{module}.py").write_text("VALUE = 1\n")
        (tests / f"test_priority_{tag}.py").write_text(
            f"import unittest\nimport {module}\n"
            f"class Priority(unittest.TestCase):\n    def test_case(self):\n{priority_body}\n")
        (tests / f"test_unknown_{tag}.py").write_text(
            f"import unittest\nclass Unknown(unittest.TestCase):\n    def test_case(self):\n{unknown_body}\n")
        plan = build_plan(root, [f"{module}.py"])
        plan_path = root / "plan.json"
        plan_path.write_text(json.dumps(plan))
        return temporary, root, plan_path

    def test_unknown_failure_is_caught_by_full_suite(self):
        temporary, root, plan_path = self.fixture("        self.assertEqual(1, 1)",
                                                  "        self.fail('unknown test failed')")
        with temporary:
            report = verify(root, plan_path, timeout=20)
            self.assertEqual(report["priority_test_count"], 1)
            self.assertTrue(report["priority"]["result"]["passed"])
            self.assertEqual(report["full_suite"]["result"]["tests_run"], 2)
            self.assertFalse(report["full_suite"]["result"]["passed"])
            self.assertFalse(report["passed"])
            self.assertIn("test_unknown_", report["first_failure"]["id"])

    def test_full_suite_passes_when_all_tests_pass(self):
        temporary, root, plan_path = self.fixture("        self.assertEqual(1, 1)",
                                                  "        self.assertTrue(True)")
        with temporary:
            report = verify(root, plan_path, timeout=20)
            self.assertTrue(report["priority"]["result"]["passed"])
            self.assertTrue(report["full_suite"]["result"]["passed"])
            self.assertTrue(report["passed"])

    def test_stale_source_is_rejected_before_execution(self):
        temporary, root, plan_path = self.fixture("        self.assertTrue(True)",
                                                  "        self.assertTrue(True)")
        with temporary:
            changed = next(root.glob("fixture_*.py"))
            changed.write_text("VALUE = 2\n")
            with self.assertRaisesRegex(ValueError, "Stale source"):
                verify(root, plan_path, timeout=20)

    def test_priority_failure_cannot_be_hidden_by_later_full_pass(self):
        body = ("        from pathlib import Path\n"
                "        if 'stratum-impact-snapshot-' in str(Path(__file__).resolve()):\n"
                "            self.fail('priority phase only')")
        temporary, root, plan_path = self.fixture(body, "        self.assertTrue(True)")
        with temporary:
            report = verify(root, plan_path, timeout=20)
            self.assertFalse(report["priority"]["result"]["passed"])
            self.assertTrue(report["full_suite"]["result"]["passed"])
            self.assertFalse(report["passed"])

    def test_priority_filesystem_effect_does_not_reach_full_suite(self):
        body = ("        from pathlib import Path\n"
                "        root = Path(__file__).resolve().parents[1]\n"
                "        marker = root / 'priority-marker'\n"
                "        if 'stratum-impact-snapshot-' in str(root):\n"
                "            marker.write_text('seen')\n"
                "        else:\n"
                "            self.assertFalse(marker.exists())")
        temporary, root, plan_path = self.fixture(body, "        self.assertTrue(True)")
        with temporary:
            report = verify(root, plan_path, timeout=20)
            self.assertTrue(report["passed"])
            self.assertFalse((root / "priority-marker").exists())

    def test_source_change_during_priority_stops_before_full_suite(self):
        body = ("        from pathlib import Path\n"
                "        Path(__file__).resolve().parents[1].joinpath('fixture_change').write_text('changed')\n"
                "        import sys\n"
                "        module = sys.modules[self.__module__].__dict__\n"
                "        Path(module['__file__']).write_text(Path(module['__file__']).read_text() + '# mutated\\n')")
        temporary, root, plan_path = self.fixture(body, "        self.assertTrue(True)")
        with temporary:
            report = verify(root, plan_path, timeout=20)
            self.assertEqual(report["status"], "stale_priority_snapshot")
            self.assertIsNone(report["full_suite"])
            self.assertFalse(report["passed"])

    def test_snapshot_rejects_symlinks_and_size_overflow(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "root"
            root.mkdir()
            (root / "source.py").write_text("VALUE = 1\n")
            (root / "link.py").symlink_to("source.py")
            with self.assertRaisesRegex(ValueError, "symlink"):
                copy_priority_snapshot(root, Path(folder) / "copy")
            (root / "link.py").unlink()
            with patch("stratum.impact.verify.MAX_SNAPSHOT_BYTES", 1):
                with self.assertRaisesRegex(ValueError, "exceeds"):
                    copy_priority_snapshot(root, Path(folder) / "small")


if __name__ == "__main__":
    unittest.main()
