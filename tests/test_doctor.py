"""Prerequisite diagnostics fail before a coding run needs missing tools."""
import sqlite3
import shutil
import unittest
from unittest.mock import patch

from stratum.doctor.check import diagnose


class DoctorTest(unittest.TestCase):
    def test_current_environment_has_core_prerequisites(self):
        report = diagnose()
        self.assertEqual(report["schema"], "stratum.doctor/1")
        self.assertTrue(report["ready"], report["checks"])
        self.assertTrue(all(item["passed"] for item in report["checks"] if item["required"]))

    def test_missing_rg_is_required_failure(self):
        with patch("stratum.doctor.check.shutil.which", side_effect=lambda name: None if name == "rg" else "/bin/echo"):
            report = diagnose()
        ripgrep = next(item for item in report["checks"] if item["name"] == "ripgrep")
        self.assertFalse(report["ready"])
        self.assertTrue(ripgrep["required"])
        self.assertFalse(ripgrep["passed"])

    def test_fts5_failure_is_not_hidden_by_sqlite_presence(self):
        with patch("stratum.doctor.check.sqlite3.connect", side_effect=sqlite3.OperationalError("no fts5")):
            report = diagnose()
        check = next(item for item in report["checks"] if item["name"] == "sqlite_fts5")
        self.assertFalse(report["ready"])
        self.assertIn("no fts5", check["detail"])

    def test_optional_tokenizer_can_be_required(self):
        with patch("stratum.doctor.check.importlib.util.find_spec", return_value=None):
            optional = diagnose()
            required = diagnose(require_tokens=True)
        self.assertTrue(optional["ready"])
        self.assertFalse(required["ready"])
        self.assertFalse(next(item for item in required["checks"] if item["name"] == "tokenizer")["passed"])

    def test_bun_is_only_required_for_selected_delegate(self):
        real_which = shutil.which
        with patch("stratum.doctor.check.shutil.which", side_effect=lambda name: None if name == "bun" else real_which(name)):
            optional = diagnose()
            required = diagnose(require_bun=True)
        self.assertTrue(optional["ready"])
        self.assertFalse(required["ready"])

    def test_docker_is_required_only_for_isolated_oracle(self):
        real_which = shutil.which
        with patch("stratum.doctor.check.shutil.which", side_effect=lambda name: None if name == "docker" else real_which(name)):
            optional = diagnose()
            required = diagnose(require_docker=True)
        self.assertTrue(optional["ready"])
        self.assertFalse(required["ready"])
        item = next(item for item in required["checks"] if item["name"] == "docker_oracle")
        self.assertTrue(item["required"])
        self.assertFalse(item["passed"])


if __name__ == "__main__":
    unittest.main()
