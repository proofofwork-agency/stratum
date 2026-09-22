import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET

from stratum.compiler import Compiler
from stratum.core import StratumError, digest, dump
from stratum.locations import failure_locations
from stratum.store import Store


class LocationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name).resolve()
        self.repo = self.base/'repo'
        self.repo.mkdir()
        self.source = self.repo/'large.py'
        self.source.write_text('# query boilerplate\n'*160 + 'def hidden(x):\n    return x - 1\n')
        self.store = Store(self.base/'state.sqlite')
        self.store.index('repo', self.repo)
        self.compiler = Compiler(self.store)
        self.version = digest(self.source.read_bytes())
        self.hint = {'path':'large.py', 'line':162, 'version':self.version}

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def report(self, text):
        path = self.base/'report.xml'
        suite = ET.Element('testsuite')
        case = ET.SubElement(suite, 'testcase')
        ET.SubElement(case, 'failure').text = text
        ET.ElementTree(suite).write(path)
        return path

    def test_tracebacks_are_bounded_and_cannot_escape_manifest(self):
        text = '\n'.join(f'File "large.py", line {i}' for i in range(1, 15))
        text += f'\nFile "{self.source}", line 162\n'
        text += '\n'.join(['File "../repo/large.py", line 1', 'File "/etc/passwd", line 1',
                           'File "unknown.py", line 1', 'File "large.py", line 0'])
        result = failure_locations(self.report(text), self.repo, {'large.py':self.version})
        self.assertEqual(len(result), 8)
        self.assertEqual(result[0], self.hint)
        self.assertTrue(all(x['version'] == self.version and x['path']=='large.py' for x in result))

    def test_common_locations_and_message_attribute(self):
        report = self.report('large.py:162: AssertionError\n    at fn (large.py:161:4)')
        self.assertEqual([x['line'] for x in failure_locations(report, self.repo, {'large.py':self.version})], [161, 162])
        report.write_text('<testsuite><testcase><failure message="large.py:162: error"/></testcase></testsuite>')
        self.assertEqual(failure_locations(report, self.repo, {'large.py':self.version}), [self.hint])

    def test_hint_includes_nonlexical_target_and_respects_budget(self):
        plain = self.compiler.research('query', ['repo'], 2500)
        enhanced = self.compiler.research('query', ['repo'], 2500, source_locations=[self.hint])
        self.assertNotIn('return x - 1', dump(plain['request']))
        self.assertIn('return x - 1', dump(enhanced['request']))
        self.assertLessEqual(enhanced['stats']['units'], 2500)
        self.assertEqual(enhanced['request']['evidence'][0]['selection_reason'], 'verification_location_hint')
        self.assertFalse(enhanced['stats']['verification_locations']['semantic_cause_verified'])

    def test_changed_excluded_out_of_scope_and_nonexistent_lines_do_not_resolve(self):
        self.store.index('filtered', self.repo, include=['not-present.py'])
        for scope, hint in [('filtered',self.hint), ('repo',{**self.hint,'line':999}),
                            ('repo',{**self.hint,'path':'../repo/large.py'})]:
            packet = self.compiler.research('unmatched', [scope], 2500, source_locations=[hint])
            self.assertEqual(packet['stats']['verification_locations']['candidate_chunks'], 0)
        self.source.write_text('def hidden(x): return x + 1\n')
        for refresh in (False, True):
            result = self.compiler.research('unmatched', ['repo'], 2500, refresh=refresh, source_locations=[self.hint])
            self.assertNotIn('return x - 1', dump(result['request']))
            self.assertFalse(result['request']['evidence'])

    def test_location_remains_subject_to_final_freshness_check(self):
        fresh = self.store.fresh
        calls = 0
        def race(row):
            nonlocal calls
            calls += 1
            if calls == 2:
                self.source.write_text('changed\n')
            return fresh(row)
        with patch.object(self.store, 'fresh', side_effect=race):
            with self.assertRaisesRegex(StratumError, 'stale during compilation'):
                self.compiler.research('unmatched', ['repo'], 2500, refresh=False, source_locations=[self.hint])

    def test_invalid_hints_fail_before_compilation(self):
        for hints in ['bad', [self.hint]*9, [{}], [{**self.hint,'line':True}],
                      [{**self.hint,'line':0}], [{**self.hint,'version':'not-sha'}]]:
            with self.assertRaises(StratumError):
                self.compiler.research('query', ['repo'], 2500, source_locations=hints)
