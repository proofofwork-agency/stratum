"""The impact aid orders every test; it never selects a subset for verification."""
from pathlib import Path
import unittest

from stratum.impact.plan import build_plan, flatten


ROOT = Path(__file__).resolve().parents[1]


class ImpactPlanTest(unittest.TestCase):
    def test_complete_stable_plan_preserves_unknowns(self):
        first = build_plan(ROOT, ["stratum/coding.py"])
        second = build_plan(ROOT, ["stratum/coding.py"])
        discovered = {test.id() for test in flatten(unittest.TestLoader().discover(str(ROOT / "tests")))}
        planned = [entry["id"] for entry in first["ordered_tests"]]
        self.assertEqual(first, second)
        self.assertEqual(len(planned), len(discovered))
        self.assertEqual(set(planned), discovered)
        self.assertTrue(first["full_suite_required"])
        self.assertTrue(any(entry["tier"] == "unknown" for entry in first["ordered_tests"]))
        self.assertTrue(any(entry["tier"] == "static_import" for entry in first["ordered_tests"]))

    def test_static_import_is_reason_and_not_coverage_claim(self):
        plan = build_plan(ROOT, ["stratum/coding.py"])
        coding_tests = [entry for entry in plan["ordered_tests"] if entry["id"].startswith("test_coding.")]
        self.assertTrue(coding_tests)
        self.assertTrue(all(entry["tier"] == "static_import" for entry in coding_tests))
        self.assertTrue(all(entry["reason"]["modules"] == ["stratum.coding"] for entry in coding_tests))
        self.assertTrue(all(entry["reason"].get("coverage") == "unknown"
                            for entry in plan["ordered_tests"] if entry["tier"] == "unknown"))

    def test_changed_path_must_be_existing_local_file(self):
        for path in ("../outside.py", "/tmp/outside.py", "stratum//coding.py", "stratum/missing.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                build_plan(ROOT, [path])

    def test_changed_test_file_has_explicit_first_tier(self):
        plan = build_plan(ROOT, ["tests/test_impact_plan.py"])
        entries = [entry for entry in plan["ordered_tests"] if entry["id"].startswith("test_impact_plan.")]
        self.assertTrue(entries)
        self.assertTrue(all(entry["tier"] == "changed_test_file" for entry in entries))
        self.assertEqual(plan["ordered_tests"][0]["tier"], "changed_test_file")


if __name__ == "__main__":
    unittest.main()
