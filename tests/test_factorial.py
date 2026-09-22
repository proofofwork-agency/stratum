import difflib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from evals.factorial import ARMS, ORDER, arm_name, freeze, materialize, summarize_usage, summary
from evals.factorial_cases import TASKS
from stratum.core import StratumError, dump


class FactorialTest(unittest.TestCase):
    def test_delegate_user_message_is_not_a_tool_execution(self):
        import shutil
        import subprocess
        if not shutil.which('bun'):
            self.skipTest('Bun required for optional delegate transport test')
        helper = Path(__file__).resolve().parents[1]/'evals/delegate_events.ts'
        code = 'import {invalidEvidenceEvent as bad} from ' + json.dumps(str(helper)) + ';\n'
        code += '''
for (const text of ['userMessage started', 'userMessage completed', 'reasoning started', 'reasoning completed']) {
  if (bad({kind:'tool',text})) throw Error('false tool execution: '+text);
}
for (const event of [{kind:'file'}, {kind:'approval'}, {kind:'tool',text:'commandExecution started'},
                     {kind:'tool',text:'userMessage shell command'}, {kind:'tool',text:'unknown completed'}]) {
  if (!bad(event)) throw Error('accepted unsafe event');
}
'''
        subprocess.run(['bun', '-e', code], check=True, timeout=10, capture_output=True)

    def test_frozen_set_has_languages_controls_and_multifile_tasks(self):
        self.assertEqual(len(TASKS), 12)
        self.assertEqual(sum(t['language'] == 'python' for t in TASKS), 6)
        self.assertEqual(sum('multi-file' in t['tags'] for t in TASKS), 10)
        self.assertEqual(sum('short-control' in t['tags'] for t in TASKS), 2)
        self.assertEqual(sum('misleading-search' in t['tags'] for t in TASKS), 2)
        for task in TASKS:
            self.assertTrue(task['smoke'] and task['heldout'])
            self.assertTrue(set(task['writable']) <= set(task['files']))
            self.assertTrue(all(task['files'][p] != v for p, v in task['reference'].items()))

    def test_order_balances_positions_and_predecessors(self):
        for position in range(4):
            self.assertEqual({row[position] for row in ORDER}, set(range(4)))
        pairs = [(row[i], row[i+1]) for row in ORDER for i in range(3)]
        self.assertEqual(len(set(pairs)), 12)

    def test_freeze_rejects_changed_runtime_and_model(self):
        with tempfile.TemporaryDirectory() as folder, patch('evals.factorial.hashes', return_value={'runtime': 'one'}):
            root = Path(folder)
            first = freeze(root, 'pinned')
            self.assertEqual(freeze(root, 'pinned'), first)
            with self.assertRaises(StratumError):
                freeze(root, 'other')
            with patch('evals.factorial.hashes', return_value={'runtime': 'changed'}):
                with self.assertRaises(StratumError):
                    freeze(root, 'pinned')

    def test_missing_usage_is_unknown_and_output_is_included(self):
        known = {'input_tokens': 10, 'output_tokens': 3, 'cached_input_tokens': 5}
        self.assertEqual(summarize_usage([known])['total_tokens'], 13)
        self.assertIsNone(summarize_usage([known, None])['total_tokens'])
        self.assertEqual(summarize_usage([known, {**known, 'cached_input_tokens': 0}])['cache_condition'], 'mixed')
        self.assertIsNone(summarize_usage([{**known, 'input_tokens': True}])['total_tokens'])

    def test_failures_cost_tokens_and_abstention_is_not_success(self):
        rows = [{'task': str(i), 'arm': 'substring-plain', 'success': i == 0,
                 'status': 'verified_candidate' if i == 0 else 'abstained',
                 'calls': 1, 'elapsed_seconds': 2, 'usage': {'total_tokens': 10}} for i in range(2)]
        result = summary(rows)
        self.assertFalse(result['complete'])
        stats = result['arms']['substring-plain']
        self.assertEqual(stats['tokens_per_success'], 20)
        self.assertEqual(stats['abstentions'], 1)
        self.assertFalse(result['default_changed'])

    def test_all_four_formats_run_without_exposing_hidden_assertions(self):
        from stratum.coding import CodingRun
        from stratum.compiler import Compiler
        from stratum.core import Meter
        from stratum.store import Store
        from stratum.workflow import command
        import sys
        task = TASKS[0]
        project = Path(__file__).resolve().parents[1]
        for arm in ARMS:
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as folder:
                base = Path(folder).resolve()
                root = base/'source'
                materialize(root, task['files'])
                catalog = base/'catalog.json'
                catalog.write_text(dump({'tasks': [task]}))
                observed = []
                def adapter(argv, cwd, timeout, stdin=None, **kw):
                    if argv != ['scripted-test-adapter']:
                        return command(argv, cwd, timeout, stdin, **kw)
                    request = json.loads(stdin)
                    observed.append(request)
                    version = request['state']['current_versions']['api.py']
                    edit = {'path': 'api.py', 'version': version}
                    before, after = task['files']['api.py'], task['reference']['api.py']
                    if arm[0] == 'substring':
                        edit.update(find=before, replace=after)
                    else:
                        edit['diff'] = ''.join(list(difflib.unified_diff(before.splitlines(True), after.splitlines(True)))[2:])
                    return {'exit_code': 0, 'timed_out': False, 'output_limit_exceeded': False,
                            'stdout': dump({'action': 'edit', 'edits': [edit]}), 'stderr': '', 'latency_ms': 0}
                store = Store(base/'db.sqlite')
                try:
                    spec = {'objective': task['objective'], 'writable': task['writable'],
                            'adapter': ['scripted-test-adapter'],
                            'verifier': [sys.executable, str(project/'evals/factorial_grader.py'), str(catalog), task['id'], '{report}'],
                            'edit_format': arm[0], 'failure_context': arm[1], 'budget': 16000}
                    with patch('stratum.coding.command', side_effect=adapter):
                        result = CodingRun(Compiler(store, Meter())).run(spec, root, arm_name(arm))
                    self.assertEqual(result['status'], 'verified_candidate', result.get('error'))
                    self.assertEqual(len(observed), 1)
                    self.assertTrue(all(e['path'] in task['files'] for e in observed[0]['evidence']))
                    self.assertNotIn('heldout', dump(observed[0]))
                    self.assertNotIn('reference', observed[0])
                finally:
                    store.close()
