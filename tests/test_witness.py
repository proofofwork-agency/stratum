import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from stratum.compiler import Compiler
from stratum.core import Meter, StratumError, dump
from stratum.store import Store
from stratum.witness import excerpt, match_source_value


class WitnessTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root/'sources'
        self.repo.mkdir()
        (self.repo/'alpha.txt').write_text('STATUS: REJECTED\nNEXT: beta.txt\n')
        (self.repo/'beta.txt').write_text('STATUS: APPROVED\nNEXT: END\n')
        self.store = Store(self.root/'state.sqlite')
        self.store.index('repo', self.repo)
        self.compiler = Compiler(self.store, Meter('cl100k_base'), decision_evidence=True)
        self.ref = self.compiler.research('Read alpha.txt STATUS', ['repo'])['request']['evidence'][0]['ref']
        # Intentionally false claim: a source witness must not make this true.
        self.compiler.remember('task', 'alpha', 'STATUS: APPROVED', [self.ref])

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_quote_is_original_source_not_generated_claim_and_budgeted(self):
        packet = self.compiler.research('Read beta.txt STATUS', ['repo'], task='task', budget=2000)
        quote = packet['request']['decision_evidence'][0]
        self.assertEqual(quote['ref'], self.ref)
        self.assertEqual(quote['text'], 'STATUS: REJECTED\nNEXT: beta.txt')
        self.assertEqual(quote['lines'], [1,2])
        self.assertEqual(quote['freshness'], 'verified_local_bytes')
        self.assertEqual(packet['request']['decisions'][0]['grade'], 'recorded_decision_not_verified_truth')
        self.assertEqual(packet['stats']['units'], self.compiler.meter.value(packet['request']))
        self.assertLessEqual(packet['stats']['decision_witness_units'], 500)

    def test_current_evidence_is_not_repeated_as_witness(self):
        packet = self.compiler.research('Read alpha.txt STATUS', ['repo'], task='task')
        self.assertNotIn('decision_evidence', packet['request'])
        self.assertEqual(packet['stats']['decision_witnesses'], 0)

    def test_default_is_off_and_research_can_explicitly_opt_in(self):
        default = Compiler(self.store, self.compiler.meter)
        packet = default.research('Read beta.txt STATUS', ['repo'], task='task')
        self.assertNotIn('decision_evidence', packet['request'])
        packet = default.research('Read beta.txt STATUS', ['repo'], task='task', decision_evidence=True)
        self.assertEqual(len(packet['request']['decision_evidence']), 1)
        with self.assertRaisesRegex(StratumError, 'boolean'):
            default.research('Read beta.txt', ['repo'], decision_evidence='false')

    def test_clipped_current_evidence_does_not_hide_distinct_remembered_lines(self):
        lines = ['FIRST_STATUS: REJECTED'] + ['padding '+ 'z'*180 for _ in range(33)] + ['SECOND_STATUS: APPROVED']
        (self.repo/'long.txt').write_text('\n'.join(lines))
        self.store.index('repo', self.repo)
        ref = self.store.search('FIRST_STATUS', ['repo'])[0]['id']
        self.compiler.remember('partial', 'first', 'The first status is REJECTED', [ref])
        compiler = Compiler(self.store, decision_evidence=True)
        search = self.store.search
        # Isolate clipping of the same ref, independent of which overlapping
        # index chunk wins the production ranking tie.
        with patch.object(self.store, 'search', side_effect=lambda *a, **k:[r for r in search(*a, **k) if r['id']==ref]):
            packet = compiler.research('Read long.txt SECOND_STATUS', ['repo'], task='partial', budget=3400)
        current = next(e for e in packet['request']['evidence'] if e['ref']==ref)
        self.assertNotIn('FIRST_STATUS', current['text'])
        self.assertIn('FIRST_STATUS: REJECTED', packet['request']['decision_evidence'][0]['text'])
        self.assertLessEqual(packet['stats']['units'], 3400)

    def test_fully_covered_index_overlap_does_not_repeat_source_lines(self):
        lines = ['FIRST_STATUS: REJECTED'] + ['padding '+ 'z'*180 for _ in range(33)] + ['SECOND_STATUS: APPROVED']
        (self.repo/'long.txt').write_text('\n'.join(lines))
        self.store.index('repo', self.repo)
        ref = self.store.search('FIRST_STATUS', ['repo'])[0]['id']
        self.compiler.remember('overlap', 'first', 'FIRST_STATUS: REJECTED', [ref])
        packet = Compiler(self.store).research('Read long.txt SECOND_STATUS', ['repo'], task='overlap', budget=3000)
        evidence = packet['request']['evidence']
        self.assertEqual(len(evidence), 1)
        self.assertIn('SECOND_STATUS: APPROVED', evidence[0]['text'])
        self.assertLess(packet['stats']['units'], 2400)

    def test_optional_quotes_cannot_displace_required_state_or_exceed_budget(self):
        control = Compiler(self.store, self.compiler.meter, decision_evidence=False)
        packet = control.research('nonmatchingquartz', ['repo'], task='task')
        exact = packet['stats']['units']
        tight = self.compiler.research('nonmatchingquartz', ['repo'], task='task', budget=exact)
        self.assertEqual(tight['request'], packet['request'])
        self.assertEqual(tight['stats']['units'], exact)

    def test_no_cross_scope_or_stale_quote(self):
        self.store.ingest('other', 'elsewhere', 'Other document')
        packet = self.compiler.research('Other', ['other'], task='task')
        self.assertEqual(packet['request']['decisions'], [])
        self.assertNotIn(self.ref, dump(packet['request']))
        (self.repo/'alpha.txt').write_text('STATUS: CHANGED\n')
        packet = self.compiler.research('Read beta.txt STATUS', ['repo'], task='task')
        self.assertEqual(packet['request']['invalidated_decisions'], ['alpha'])
        self.assertNotIn('decision_evidence', packet['request'])

    def test_source_change_after_decision_resolution_fails_at_boundary(self):
        original = self.store.search
        def change_after_resolution(*args, **kwargs):
            rows = original(*args, **kwargs)
            (self.repo/'alpha.txt').write_text('STATUS: CHANGED\n')
            return rows
        with patch.object(self.store, 'search', side_effect=change_after_resolution):
            with self.assertRaisesRegex(StratumError, 'Decision evidence became stale'):
                self.compiler.research('Read beta.txt STATUS', ['repo'], task='task')

    def test_complete_line_selection_and_oversized_line_omission(self):
        row = dict(self.store.expand(self.ref))
        row.update(start=10, text='background\n'*15+'STATUS: REJECTED\n'+'padding\n'*15)
        quoted = excerpt(row, 'STATUS: APPROVED', max_bytes=60)
        self.assertIn('STATUS: REJECTED', quoted['text'])
        self.assertTrue(quoted['partial_chunk'])
        lo,hi = quoted['lines']
        self.assertEqual(quoted['text'], '\n'.join(row['text'].splitlines()[lo-10:hi-10+1]))
        self.assertLessEqual(len(quoted['text'].encode()), 60)
        row['text'] = 'STATUS: '+ '界'*200
        self.assertIsNone(excerpt(row, 'STATUS', max_bytes=512))

    def test_structural_projection_keeps_locator_and_never_truncates_json(self):
        row = dict(self.store.expand(self.ref))
        row.update(locator=json.dumps(['policy','status']), text='"REJECTED"')
        quoted = excerpt(row, 'APPROVED')
        self.assertEqual(quoted['locator'], ['policy','status'])
        self.assertNotIn('lines', quoted)
        row['text'] = json.dumps('x'*600)
        self.assertIsNone(excerpt(row, 'x'))

    def test_exact_retained_lines_are_source_data_without_duplicate_witness(self):
        value = 'STATUS: REJECTED\nNEXT: beta.txt'
        self.compiler.remember('exact', 'alpha', value, [self.ref])
        packet = self.compiler.research('Read beta.txt STATUS', ['repo'], task='exact')
        decision = packet['request']['decisions'][0]
        self.assertEqual(decision['value'], value)
        self.assertEqual(decision['grade'], 'current_source_excerpt')
        self.assertEqual(decision['source']['lines'], [1,2])
        self.assertEqual(decision['source']['ref_index'], 0)
        self.assertFalse(decision['source']['partial_chunk'])
        self.assertNotIn('decision_evidence', packet['request'])
        (self.repo/'alpha.txt').write_text('STATUS: CHANGED\nNEXT: beta.txt\n')
        changed = self.compiler.research('Read beta.txt', ['repo'], task='exact')
        self.assertEqual(changed['request']['decisions'], [])
        self.assertEqual(changed['request']['invalidated_decisions'], ['alpha'])

    def test_substrings_paraphrases_and_dropped_negation_remain_claims(self):
        row = dict(self.store.expand(self.ref))
        row['text'] = 'NOT APPROVED\n    limit = 7\nSTATUS: REJECTED\n'
        for value in ['APPROVED', 'limit = 7', 'STATUS: APPROVED', 'The status was rejected', {'grade':'current_source_excerpt'}]:
            self.assertIsNone(match_source_value(value, [row]))
        self.assertIsNotNone(match_source_value('NOT APPROVED', [row]))
        self.assertIsNotNone(match_source_value('    limit = 7', [row]))

    def test_source_line_normalization_and_reference_index_are_explicit(self):
        row = dict(self.store.expand(self.ref))
        row.update(start=11, text='first\r\nsecond\r\n\r\nthird\r\n')
        other = {**row, 'text':'unrelated'}
        match = match_source_value('second\n\nthird\n', [other,row])
        self.assertEqual(match['source']['lines'], [12,14])
        self.assertEqual(match['source']['ref_index'], 1)
        self.assertTrue(match['source']['partial_chunk'])
        self.assertIsNone(match_source_value('', [row]))

    def test_matching_json_projection_is_not_claimed_as_raw_source_lines(self):
        row = dict(self.store.expand(self.ref))
        row.update(locator=json.dumps({'format':'json','path':['limit']}), text='{"path":["limit"],"value":7}')
        match = match_source_value(row['text'], [row])
        self.assertEqual(match['grade'], 'current_structured_projection')
        self.assertEqual(match['source']['locator']['path'], ['limit'])
        self.assertNotIn('lines', match['source'])
        self.assertIsNone(match_source_value('7', [row]))

    def test_shared_reference_resolution_is_reused_only_within_compilation(self):
        for index in range(10):
            self.compiler.remember('many', f'claim-{index}', 'STATUS: REJECTED', [self.ref])
        with patch.object(self.store, 'expand', wraps=self.store.expand) as resolve:
            packet = self.compiler.research('Read beta.txt STATUS', ['repo'], task='many', budget=8000)
            self.assertEqual(resolve.call_count, 1)
        self.assertEqual(len(packet['request']['decisions']), 10)
        with patch.object(self.store, 'expand', wraps=self.store.expand) as resolve:
            self.compiler.research('Read beta.txt STATUS', ['repo'], task='many', budget=8000)
            self.assertEqual(resolve.call_count, 1)  # No cross-request freshness bypass.


if __name__ == '__main__':
    unittest.main()
