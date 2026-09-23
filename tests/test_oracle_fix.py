"""The supported oracle fix entry point fails closed before model inference."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from stratum.oracle.fix import main


class OracleFixTest(unittest.TestCase):
    def setUp(self):
        home = Path(__file__).resolve().parents[1] / ".stratum"
        home.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="stratum-oracle-fix-", dir=home)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.catalog = self.base / "catalog.json"
        self.catalog.write_text(json.dumps({"module": "arithmetic", "function": "add",
                                            "cases": [{"args": [2, 3], "kwargs": {}, "expected": 5}]}))
        self.args = ["Fix addition", "--root", str(self.root), "--catalog", str(self.catalog),
                     "--write", "arithmetic.py", "--run", "oracle-fix-test",
                     "--db", str(self.base / "state.sqlite")]

    def call(self, args):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            return main(args)

    def test_catalog_inside_project_refuses_before_model_or_docker(self):
        inside = self.root / "catalog.json"
        inside.write_bytes(self.catalog.read_bytes())
        args = self.args.copy()
        args[args.index(str(self.catalog))] = str(inside)
        with patch("stratum.oracle.fix.shutil.which") as docker, patch(
                "stratum.oracle.fix.CodingRun.run") as coding:
            self.assertEqual(self.call(args), 2)
            docker.assert_not_called()
            coding.assert_not_called()

    def test_missing_docker_refuses_before_model(self):
        with patch("stratum.oracle.fix.shutil.which", return_value=None), patch(
                "stratum.oracle.fix.CodingRun.run") as coding:
            self.assertEqual(self.call(self.args), 2)
            coding.assert_not_called()

    def test_unshared_candidate_mount_refuses_before_model(self):
        with patch("stratum.oracle.fix.shutil.which", return_value="/usr/bin/docker"), patch(
                "stratum.oracle.fix.subprocess.run",
                return_value=subprocess.CompletedProcess([], 1, "", "mount denied")), patch(
                "stratum.oracle.fix.CodingRun.run") as coding:
            self.assertEqual(self.call(self.args), 2)
            coding.assert_not_called()

    def test_invalid_oracle_timeout_refuses_before_model_or_docker(self):
        with patch("stratum.oracle.fix.shutil.which") as docker, patch(
                "stratum.oracle.fix.CodingRun.run") as coding:
            self.assertEqual(self.call([*self.args, "--oracle-timeout", "0"]), 2)
            docker.assert_not_called()
            coding.assert_not_called()

    def test_timeout_without_cleanup_margin_refuses_before_model_or_docker(self):
        with patch("stratum.oracle.fix.shutil.which") as docker, patch(
                "stratum.oracle.fix.CodingRun.run") as coding:
            self.assertEqual(self.call([*self.args, "--timeout", "60"]), 2)
            docker.assert_not_called()
            coding.assert_not_called()

    @unittest.skipUnless(shutil.which("docker"), "Docker unavailable")
    def test_adapter_and_verifier_are_isolated_in_run_spec(self):
        (self.root / "arithmetic.py").write_text("def add(a,b):\n    return a-b\n")
        with patch("stratum.oracle.fix.CodingRun.run", return_value={"status": "failed"}) as coding:
            self.assertEqual(self.call(self.args), 1)
        spec = coding.call_args.args[0]
        self.assertEqual(spec["adapter"][1:4], ["-I", "-m", "stratum.codex_adapter"])
        self.assertEqual(spec["verifier"][1:4], ["-I", "-m", "stratum.oracle.docker_verify"])
        self.assertEqual(spec["min_tests"], 1)

    @unittest.skipUnless(shutil.which("docker"), "Docker unavailable")
    def test_http_model_adapter_is_isolated_in_run_spec(self):
        model_config = self.base / "model.json"
        model_config.write_text("{}")
        with patch("stratum.oracle.fix.CodingRun.run", return_value={"status": "failed"}) as coding:
            self.assertEqual(self.call([*self.args, "--model-config", str(model_config)]), 1)
        spec = coding.call_args.args[0]
        self.assertEqual(spec["adapter"][1:4], ["-I", "-m", "stratum.model"])
        self.assertEqual(spec["adapter"][4], str(model_config))

    @unittest.skipUnless(shutil.which("docker"), "Docker unavailable")
    def test_correct_function_passes_without_model_and_ignores_candidate_adapter(self):
        (self.root / "arithmetic.py").write_text("def add(a,b):\n    return a+b\n")
        fake = self.root / "stratum"
        fake.mkdir()
        (fake / "__init__.py").write_text("")
        marker = self.base / "host-marker"
        (fake / "codex_adapter.py").write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n")
        self.assertEqual(self.call(self.args), 0)
        self.assertFalse(marker.exists())
        self.assertIn("return a+b", (self.root / "arithmetic.py").read_text())


if __name__ == "__main__":
    unittest.main()
