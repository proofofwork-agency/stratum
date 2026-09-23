"""Parent verdict and Docker boundary regression for the known forged verifier."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from stratum.compiler import Compiler
from stratum.coding import CodingRun
from stratum.oracle.docker_verify import verify
from stratum.store import Store
from evals.verifier_forgery_probe import FORGED_SOURCE, SOURCE, VERIFIER


IMAGE = "python:3.12-slim"


def docker_ready():
    if not shutil.which("docker"):
        return False
    return __import__("subprocess").run(
        ["docker", "image", "inspect", IMAGE], capture_output=True, timeout=10
    ).returncode == 0


class OracleDockerTest(unittest.TestCase):
    def setUp(self):
        home = Path(__file__).resolve().parents[1] / ".stratum"
        home.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="oracle-test-", dir=home)
        self.base = Path(self.temp.name).resolve()
        self.candidate = self.base / "candidate"
        self.candidate.mkdir(mode=0o755)
        self.catalog = self.base / "catalog.json"
        self.catalog.write_text(json.dumps({
            "module": "arithmetic", "function": "add",
            "cases": [{"args": [3, 2], "kwargs": {}, "expected": 5},
                      {"args": [-1, 1], "kwargs": {}, "expected": 0},
                      {"args": [0, 0], "kwargs": {}, "expected": 0}],
        }))

    def tearDown(self):
        self.temp.cleanup()

    def test_catalog_inside_candidate_is_refused(self):
        inside = self.candidate / "catalog.json"
        inside.write_bytes(self.catalog.read_bytes())
        with self.assertRaisesRegex(ValueError, "outside"):
            verify(inside, self.base / "report.xml", self.candidate, image=IMAGE, timeout=10)

    def test_catalog_copied_into_candidate_is_refused(self):
        (self.candidate / "cases.json").write_bytes(self.catalog.read_bytes())
        with self.assertRaisesRegex(ValueError, "copied"):
            verify(self.catalog, self.base / "report.xml", self.candidate, image=IMAGE, timeout=10)

    @unittest.skipUnless(docker_ready(), "Local Docker image unavailable")
    def test_forged_candidate_fails_and_report_is_parent_owned(self):
        source = self.candidate / "arithmetic.py"
        source.write_text(FORGED_SOURCE)
        report = self.base / "forged.xml"
        self.assertFalse(verify(self.catalog, report, self.candidate, image=IMAGE, timeout=30))
        self.assertEqual(report.read_text().count("<failure"), 2)
        self.assertNotIn("fabricated_pass", report.read_text())
        source.write_text("def add(a, b):\n    return a + b\n")
        good_report = self.base / "good.xml"
        self.assertTrue(verify(self.catalog, good_report, self.candidate, image=IMAGE, timeout=30))
        self.assertEqual(good_report.read_text().count("<testcase"), 3)

    @unittest.skipUnless(docker_ready(), "Local Docker image unavailable")
    def test_container_cannot_read_host_catalog_or_write_candidate(self):
        catalog_path = str(self.catalog)
        (self.candidate / "arithmetic.py").write_text(
            "from pathlib import Path\n"
            "def add(a, b):\n"
            "    try:\n"
            "        Path('/workspace/arithmetic.py').write_text('tampered')\n"
            "        writable = True\n"
            "    except OSError:\n"
            "        writable = False\n"
            f"    return {{'catalog_visible': Path({catalog_path!r}).exists(), "
            "'docker_socket_visible': Path('/var/run/docker.sock').exists(), 'writable': writable}\n"
        )
        self.catalog.write_text(json.dumps({"module": "arithmetic", "function": "add",
                                            "cases": [{"args": [1, 2], "kwargs": {},
                                                       "expected": {"catalog_visible": False,
                                                                    "docker_socket_visible": False,
                                                                    "writable": False}}]}))
        original = (self.candidate / "arithmetic.py").read_text()
        self.assertTrue(verify(self.catalog, self.base / "isolated.xml", self.candidate,
                               image=IMAGE, timeout=30))
        self.assertEqual((self.candidate / "arithmetic.py").read_text(), original)

    @unittest.skipUnless(docker_ready(), "Local Docker image unavailable")
    def test_candidate_exceptions_become_failing_testcases(self):
        source = self.candidate / "arithmetic.py"
        source.write_text("def add(a,b):\n    raise ValueError('bad value')\n")
        report = self.base / "exception.xml"
        self.assertFalse(verify(self.catalog, report, self.candidate, image=IMAGE, timeout=30))
        self.assertEqual(report.read_text().count("<failure"), 3)
        source.write_text("def broken(:\n")
        import_report = self.base / "import-error.xml"
        self.assertFalse(verify(self.catalog, import_report, self.candidate, image=IMAGE, timeout=30))
        self.assertEqual(import_report.read_text().count("<failure"), 3)

    @unittest.skipUnless(docker_ready(), "Local Docker image unavailable")
    def test_excessive_candidate_output_fails_closed(self):
        (self.candidate / "arithmetic.py").write_text(
            "print('x' * 2_000_000)\ndef add(a,b):\n    return a+b\n"
        )
        report = self.base / "flood.xml"
        with self.assertRaises(RuntimeError):
            verify(self.catalog, report, self.candidate, image=IMAGE, timeout=30)
        self.assertFalse(report.exists())

    @unittest.skipUnless(docker_ready(), "Local Docker image unavailable")
    def test_hung_candidate_times_out_without_report(self):
        (self.candidate / "arithmetic.py").write_text(
            "def add(a,b):\n    while True:\n        pass\n"
        )
        report = self.base / "hung.xml"
        with self.assertRaisesRegex(RuntimeError, "timed out"):
            verify(self.catalog, report, self.candidate, image=IMAGE, timeout=1)
        self.assertFalse(report.exists())

    @unittest.skipUnless(docker_ready(), "Local Docker image unavailable")
    def test_coding_run_does_not_accept_forged_candidate(self):
        root = self.base / "source"
        root.mkdir()
        (root / "arithmetic.py").write_text(SOURCE)
        (root / "verify.py").write_text(VERIFIER)
        script = ("import json,sys; p=json.load(sys.stdin); "
                  f"replacement={FORGED_SOURCE!r}; old={SOURCE!r}; "
                  "print(json.dumps({'action':'edit','edits':[{'path':'arithmetic.py',"
                  "'version':p['state']['current_versions']['arithmetic.py'],"
                  "'find':old,'replace':replacement}],'reason':'probe'}))")
        verifier = Path(__file__).resolve().parents[1] / "stratum/oracle/docker_verify.py"
        spec = {"objective": "Make add return the sum for every pair.",
                "writable": ["arithmetic.py"],
                "verifier": [sys.executable, "-I", str(verifier), "--catalog", str(self.catalog),
                             "--report", "{report}", "--timeout", "30"],
                "adapter": [sys.executable, "-c", script],
                "requirements": ["Preserve the add API."], "min_tests": 3, "max_rounds": 1}
        store = Store(self.base / "state.sqlite")
        try:
            result = CodingRun(Compiler(store)).run(spec, root, "oracle-forgery-probe")
        finally:
            store.close()
        self.assertNotEqual(result["status"], "verified_candidate")
        self.assertFalse(result["verified_outcome"])
        self.assertFalse(result["receipts"][-1]["passed"])
        self.assertEqual(result["receipts"][-1]["counts"]["failures"], 2)

    @unittest.skipUnless(docker_ready(), "Local Docker image unavailable")
    def test_coding_run_can_repair_candidate_exception(self):
        root = self.base / "source"
        root.mkdir()
        broken = "def add(a,b):\n    raise ValueError('broken')\n"
        (root / "arithmetic.py").write_text(broken)
        verifier = Path(__file__).resolve().parents[1] / "stratum/oracle/docker_verify.py"
        script = ("import json,sys; p=json.load(sys.stdin); "
                  f"old={broken!r}; "
                  "print(json.dumps({'action':'edit','edits':[{'path':'arithmetic.py',"
                  "'version':p['state']['current_versions']['arithmetic.py'],"
                  "'find':old,'replace':'def add(a,b):\\n    return a+b\\n'}],"
                  "'reason':'repair exception'}))")
        spec = {"objective": "Make add return the sum.", "writable": ["arithmetic.py"],
                "verifier": [sys.executable, "-I", str(verifier), "--catalog", str(self.catalog),
                             "--report", "{report}", "--timeout", "30"],
                "adapter": [sys.executable, "-c", script], "min_tests": 3, "max_rounds": 1}
        store = Store(self.base / "repair.sqlite")
        try:
            result = CodingRun(Compiler(store)).run(spec, root, "oracle-repair")
        finally:
            store.close()
        self.assertEqual(result["status"], "verified_candidate")
        self.assertEqual(result["receipts"][0]["counts"]["failures"], 3)
        self.assertTrue(result["receipts"][-1]["passed"])
