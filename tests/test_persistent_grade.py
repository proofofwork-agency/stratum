import unittest

from evals.persistent_grade import cumulative_grade, edit_grade


class PersistentGradeTest(unittest.TestCase):
    def test_later_exact_edit_remains_promotable_after_earlier_failure(self):
        original = {"first.ts": "old-first", "second.ts": "old-second"}
        before = dict(original)
        candidate = {**before, "second.ts": "new-second"}
        verdict = edit_grade(before, candidate, "second.ts", "new-second")
        self.assertTrue(verdict["passed"])
        self.assertFalse(cumulative_grade(candidate, original,
                                          {"first.ts": "new-first", "second.ts": "new-second"},
                                          {"first.ts", "second.ts"}))

    def test_protected_change_or_extra_file_rejects_promotion(self):
        before = {"first.ts": "old-first", "second.ts": "old-second"}
        for candidate in (
            {"first.ts": "changed", "second.ts": "new-second"},
            {"first.ts": "old-first", "second.ts": "new-second", "extra.ts": "x"},
        ):
            with self.subTest(candidate=candidate):
                self.assertFalse(edit_grade(before, candidate, "second.ts", "new-second")["passed"])


if __name__ == "__main__":
    unittest.main()
