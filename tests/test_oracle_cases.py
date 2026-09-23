"""Parent-owned language-neutral Docker case boundary."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

from stratum.oracle.docker_cases import load_plan, preflight, verify


IMAGE = 'python:3.12-slim'


def docker_ready():
    return bool(shutil.which('docker')) and subprocess.run(
        ['docker', 'image', 'inspect', IMAGE], capture_output=True, timeout=10
    ).returncode == 0


class DockerCasesTest(unittest.TestCase):
    def setUp(self):
        shared = Path(__file__).resolve().parents[1] / '.stratum'
        shared.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix='docker-cases-', dir=shared)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.candidate = self.base / 'candidate'
        self.candidate.mkdir()
        (self.candidate / 'arithmetic.py').write_text('def add(a,b):\n    return a+b\n')
        self.plan = self.base / 'plan.json'
        cases = []
        for name, a, b, expected in [('positive', 3, 2, '5\n'), ('mixed', -1, 1, '0\n')]:
            cases.append({'name': name,
                          'argv': ['python', '-I', '-c',
                                   f"import sys;sys.path.insert(0,'/workspace');from arithmetic import add;print(add({a},{b}))"],
                          'stdin': '', 'expected_stdout': expected, 'expected_exit': 0})
        self.plan.write_text(json.dumps({'image': IMAGE, 'cases': cases}))

    def test_plan_is_external_and_requires_real_cases(self):
        self.assertEqual(len(load_plan(self.plan)['cases']), 2)
        inside = self.candidate / 'plan.json'
        inside.write_bytes(self.plan.read_bytes())
        with self.assertRaisesRegex(ValueError, 'outside'):
            preflight(self.candidate, inside, self.base)
        inside.unlink()
        link = self.base / 'link.json'
        link.symlink_to(self.plan)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            preflight(self.candidate, link, self.base)
        plan = json.loads(self.plan.read_text())
        plan['cases'] = plan['cases'][:1]
        self.plan.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, '2..20'):
            load_plan(self.plan)

    @unittest.skipUnless(docker_ready(), 'Local Docker image unavailable')
    def test_expected_outputs_are_compared_by_parent(self):
        self.assertTrue(verify(self.plan, self.base / 'good.xml', self.candidate, timeout=30))
        (self.candidate / 'arithmetic.py').write_text('def add(a,b):\n    return a-b\n')
        self.assertFalse(verify(self.plan, self.base / 'bad.xml', self.candidate, timeout=30))
        cases = list(ET.parse(self.base / 'bad.xml').getroot().iter('testcase'))
        self.assertEqual(len(cases), 2)
        self.assertEqual(sum(c.find('failure') is not None for c in cases), 2)
        self.assertIn('Observed stdout (untrusted): 1', cases[0].find('failure').text)

    @unittest.skipUnless(docker_ready(), 'Local Docker image unavailable')
    def test_copied_plan_is_rejected_before_candidate_execution(self):
        (self.candidate / 'copied.json').write_bytes(self.plan.read_bytes())
        with self.assertRaisesRegex(ValueError, 'copied'):
            verify(self.plan, self.base / 'rejected.xml', self.candidate, timeout=30)
        self.assertFalse((self.base / 'rejected.xml').exists())


if __name__ == '__main__':
    unittest.main()
