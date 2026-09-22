import tempfile
import unittest
from pathlib import Path

from stratum.accounting import coding_report
from stratum.compiler import Compiler
from stratum.core import dump, StratumError
from stratum.signals import failure_signal
from stratum.store import Store


class DependencyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root/'repo'
        self.repo.mkdir()
        self.store = Store(self.root/'state.sqlite')
        self.compiler = Compiler(self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def write(self, path, text):
        target = self.repo/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def query(self, **kwargs):
        self.store.index('repo', self.repo)
        return self.compiler.research('calculate_total', ['repo'], 6000, seed_paths=['src/app/checkout.py'], **kwargs)

    def test_import_resolves_definition_beyond_first_chunk_without_model_turn(self):
        self.write('src/app/checkout.py', 'from .policy import RATE\ndef calculate_total(n):\n    return n * RATE\n')
        self.write('src/app/policy.py', '# unrelated\n'*100+'RATE = 0.875\n')
        plain = self.query(dependency_depth=0)
        enhanced = self.query(dependency_depth=1)
        self.assertNotIn('RATE = 0.875', dump(plain['request']))
        self.assertIn('RATE = 0.875', dump(enhanced['request']))
        self.assertLessEqual(enhanced['stats']['units'], 6000)
        self.assertEqual(enhanced['stats']['dependency_planning']['resolved_edges'], 1)
        self.assertFalse(enhanced['stats']['dependency_planning']['runtime_resolution_verified'])

    def test_two_hop_cycle_stops_at_depth_and_scope_boundaries(self):
        self.write('src/app/checkout.py', 'from .policy import RATE\ndef calculate_total(n): return n * RATE\n')
        self.write('src/app/policy.py', 'from .levels import RATE\n')
        self.write('src/app/levels.py', 'from .policy import MARKER\nRATE = 17\n')
        one = self.query(dependency_depth=1)
        two = self.query(dependency_depth=2)
        self.assertNotIn('RATE = 17', dump(one['request']))
        self.assertIn('RATE = 17', dump(two['request']))
        self.assertLessEqual(two['stats']['dependency_planning']['sources_inspected'], 3)
        external = self.root/'external'
        external.mkdir()
        (external/'policy.py').write_text('RATE = "SECRET_OTHER_SCOPE"')
        self.store.index('external', external)
        self.assertNotIn('SECRET_OTHER_SCOPE', dump(self.query(dependency_depth=2)))

    def test_ambiguous_absolute_module_is_not_guessed(self):
        self.write('src/app/checkout.py', 'from policy import RATE\ndef calculate_total(n): return n * RATE\n')
        self.write('policy.py', 'RATE = 11\n')
        self.write('src/policy.py', 'RATE = 23\n')
        result = self.query(dependency_depth=1)
        self.assertEqual(result['stats']['dependency_planning']['ambiguous_edges'], 1)
        self.assertNotIn('RATE = 11', dump(result['request']))
        self.assertNotIn('RATE = 23', dump(result['request']))

    def test_changed_dependency_is_not_served_from_syntax_cache(self):
        self.write('src/app/checkout.py', 'from .policy import RATE\ndef calculate_total(n): return n * RATE\n')
        self.write('src/app/policy.py', 'RATE = 11\n')
        self.query(dependency_depth=1)
        self.write('src/app/policy.py', 'RATE = 23\n')
        result = self.compiler.research('calculate_total', ['repo'], 6000, refresh=False,
                                        seed_paths=['src/app/checkout.py'], dependency_depth=1)
        self.assertNotIn('RATE = 11', dump(result['request']))
        result = self.query(dependency_depth=1)
        self.assertIn('RATE = 23', dump(result['request']))

    def test_filtered_import_is_not_accessed_and_bad_syntax_is_bounded(self):
        self.write('src/app/checkout.py', 'from .policy import RATE\ndef calculate_total(n): return n * RATE\n')
        self.write('src/app/policy.py', 'RATE = "EXCLUDED"\n')
        self.store.index('filtered', self.repo, include=['src/app/checkout.py'])
        result = self.compiler.research('calculate_total', ['filtered'], 6000,
                                        seed_paths=['src/app/checkout.py'], dependency_depth=1)
        self.assertNotIn('EXCLUDED', dump(result['request']))
        self.assertEqual(result['stats']['dependency_planning']['unresolved_edges'], 1)
        self.write('src/app/checkout.py', 'def calculate_total(:\n')
        self.assertEqual(self.query(dependency_depth=1)['stats']['dependency_planning']['resolved_edges'], 0)

    def test_invalid_dependency_configuration(self):
        self.store.index('repo', self.repo)
        for kwargs in [{'seed_paths':'bad'}, {'seed_paths':['a.py']*17}, {'dependency_depth':True}, {'dependency_depth':3}]:
            with self.assertRaises(StratumError):
                self.compiler.research('query', ['repo'], **kwargs)


class SignalsAndAccountingTest(unittest.TestCase):
    def test_junit_failures_survive_a_noisy_log_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder)/'junit.xml'
            report.write_text('<testsuite><testcase name="discount_boundary"><failure message="Expected 8, got 10">assert total == 8</failure></testcase></testsuite>')
            noise = 'Successful cleanup; nothing relevant\n'*2000
            result = failure_signal(report, noise, '')
            self.assertIn('Expected 8, got 10', dump(result))
            self.assertNotIn('Successful cleanup', dump(result))
            self.assertLess(len(dump(result).encode()), 300)

    def test_failure_unicode_and_escaping_fit_actual_byte_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder)/'junit.xml'
            report.write_text('<testsuite>'+('<testcase name="test"><failure>'+'漢\\&quot;'*500+'</failure></testcase>')*20+'</testsuite>')
            for budget in [128, 256, 1600]:
                result = failure_signal(report, '', '', budget)
                self.assertLessEqual(len(dump(result).encode()), budget)
                self.assertEqual(len(result['failures'])+result['omitted_failures'], 20)

    def test_no_junit_failure_preserves_bounded_process_output(self):
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder)/'junit.xml'
            report.write_text('<testsuite><testcase/></testsuite>')
            result = failure_signal(report, 'a'*4000, 'actual exit error')
            self.assertIn('actual exit error', dump(result))
            self.assertLessEqual(len(dump(result).encode()), 1600)

    def test_partial_usage_and_cli_request_count_remain_unknown(self):
        state = {'run':'example','status':'failed','rounds':[
            {'usage':{'source':'codex_cli_reported','raw':{'input_tokens':100,'cached_input_tokens':80,'output_tokens':7}}},
            {'usage':None}], 'receipts':[], 'input_units':200, 'meter':'utf8_bytes'}
        report = coding_report(state)
        self.assertIsNone(report['reported_usage']['input_tokens']['total'])
        self.assertEqual(report['reported_usage']['input_tokens']['known_subtotal'], 100)
        self.assertEqual(report['reported_usage']['input_tokens']['unknown_attempts'], 1)
        self.assertIsNone(report['reported_usage']['provider_calls']['total'])
        self.assertIsNone(report['billed_cost_usd'])

    def test_provider_usage_and_no_call_zero_are_distinct(self):
        state = {'run':'x','status':'already_passes','rounds':[]}
        self.assertEqual(coding_report(state)['reported_usage']['provider_calls']['total'], 0)
        state['rounds'] = [{'usage':{'source':'provider_reported','input_tokens':100,'cached_input_tokens':25,'output_tokens':20,'provider_calls':1,'estimated_cost_usd':0.02}}]
        result = coding_report(state)
        self.assertEqual(result['input_plus_output_tokens'], 120)
        self.assertEqual(result['reported_usage']['estimated_cost_usd']['total'], 0.02)
        self.assertIsNone(result['billed_cost_usd'])
