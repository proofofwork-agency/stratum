"""Document the Python module-resolution boundary used by safe adapter specs."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest


class AdapterIsolationTest(unittest.TestCase):
    def test_isolated_python_excludes_candidate_package_from_adapter_import(self):
        with tempfile.TemporaryDirectory(prefix="stratum-adapter-import-") as temporary:
            base = Path(temporary)
            candidate = base / "candidate"
            package = candidate / "stratum"
            package.mkdir(parents=True)
            marker = base / "host-marker"
            (package / "__init__.py").write_text("")
            for module in ("codex_adapter", "model"):
                with self.subTest(module=module):
                    (package / f"{module}.py").write_text(
                        f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n"
                    )
                    environment = {**os.environ, "PYTHONPATH": str(candidate)}
                    ordinary = subprocess.run([sys.executable, "-c", f"import stratum.{module}"],
                                              cwd=candidate, env=environment,
                                              capture_output=True, text=True, timeout=10)
                    self.assertEqual(ordinary.returncode, 0, ordinary.stderr)
                    self.assertTrue(marker.exists())
                    marker.unlink()
                    isolated = subprocess.run([sys.executable, "-I", "-c",
                                               f"import stratum.{module} as m; print(m.__file__)"],
                                              cwd=candidate, env=environment,
                                              capture_output=True, text=True, timeout=10)
                    self.assertEqual(isolated.returncode, 0, isolated.stderr)
                    self.assertFalse(marker.exists())
                    self.assertFalse(Path(isolated.stdout.strip()).resolve().is_relative_to(candidate))
                    launched = subprocess.run([sys.executable, "-I", "-m", f"stratum.{module}", "--help"],
                                              cwd=candidate, env=environment,
                                              capture_output=True, text=True, timeout=10)
                    self.assertEqual(launched.returncode, 0, launched.stderr)
                    self.assertIn("usage:", launched.stdout.lower())
                    self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
