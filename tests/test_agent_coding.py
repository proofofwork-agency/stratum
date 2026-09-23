import json
from pathlib import Path
import sys
import tempfile
import unittest

from stratum.agent_coding import parse_agent_events
from stratum.accounting import coding_report
from stratum.coding import CodingRun
from stratum.compiler import Compiler
from stratum.core import StratumError
from stratum.exact_edits import compile_exact_replacements
from stratum.store import Store


FAKE_AGENT = '''import json,sys
from pathlib import Path
request=json.load(sys.stdin)
root=Path(request['cwd'])
mode=sys.argv[1]
if mode in ('good','wrong_model'):
    path=root/'arithmetic.py'
    path.write_text(path.read_text().replace('return a - b','return a + b'))
if mode=='feedback':
    path=root/'arithmetic.py'
    source=path.read_text()
    if 'return a - b' in source:
        path.write_text(source.replace('return a - b','return a * b'))
    elif 'wrong sum' in request['prompt']:
        path.write_text(source.replace('return a * b','return a + b'))
if mode=='protected':
    (root/'verify.py').write_text('tampered')
message={'type':'message_end','message':{'role':'assistant','provider':'zai',
    'model':'wrong-model' if mode=='wrong_model' else 'glm-5.3-flash',
    'stopReason':'stop','content':[{'type':'text','text':'done'}],
    'usage':{'input':10,'output':2,'cacheRead':3,'cacheWrite':0,'totalTokens':15,
             'cost':{'total':0.001}}}}
print(json.dumps(message))
'''

VERIFIER = '''import sys,xml.etree.ElementTree as ET
from arithmetic import add
suite=ET.Element('testsuite');case=ET.SubElement(suite,'testcase',name='add')
if add(3,2)!=5: ET.SubElement(case,'failure').text='wrong sum'
ET.ElementTree(suite).write(sys.argv[1])
sys.exit(add(3,2)!=5)
'''


class AgentCodingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'repo'
        self.root.mkdir()
        (self.root / 'arithmetic.py').write_text('def add(a, b):\n    return a - b\n')
        (self.root / 'verify.py').write_text('protected source')
        self.store = Store(self.base / 'state.sqlite')
        self.addCleanup(self.store.close)
        self.runner = CodingRun(Compiler(self.store))

    def spec(self, mode):
        return {'objective': 'Make add return a + b.', 'writable': ['arithmetic.py'],
                'agent': [sys.executable, '-c', FAKE_AGENT, mode],
                'agent_model': 'zai/glm-5.3-flash',
                'verifier': [sys.executable, '-c', VERIFIER, '{report}'],
                'require_edit': True, 'max_rounds': 1}

    def test_verified_candidate_is_promoted_explicitly(self):
        state = self.runner.run(self.spec('good'), self.root, 'good')
        self.assertEqual(state['status'], 'verified_candidate', state)
        self.assertEqual(state['model_tokens'], 15)
        accounting = coding_report(state)
        self.assertEqual(accounting['agent_model_tokens'], 15)
        self.assertEqual(accounting['input_plus_output_tokens'], 15)
        self.assertEqual(accounting['reported_usage']['provider_calls']['total'], 1)
        self.assertEqual(accounting['reported_usage']['cached_input_tokens']['total'], 3)
        self.assertEqual(len(state['receipts']), 2)
        self.assertIn('return a - b', (self.root / 'arithmetic.py').read_text())
        self.assertIn('+    return a + b', Path(state['patch']).read_text())
        self.assertEqual(self.runner.promote('good')['status'], 'applied')
        self.assertIn('return a + b', (self.root / 'arithmetic.py').read_text())

    def test_protected_mutation_and_wrong_model_fail_closed(self):
        for mode in ('protected', 'wrong_model'):
            state = self.runner.run(self.spec(mode), self.root, mode)
            self.assertEqual(state['status'], 'failed', state)
            self.assertIn('return a - b', (self.root / 'arithmetic.py').read_text())
            with self.assertRaises(StratumError):
                self.runner.promote(mode)

    def test_agent_receives_structured_junit_failure_for_second_round(self):
        spec = self.spec('feedback')
        spec['max_rounds'] = 2
        state = self.runner.run(spec, self.root, 'feedback')
        self.assertEqual(state['status'], 'verified_candidate', state)
        self.assertEqual(len(state['rounds']), 2)
        self.assertEqual(state['model_tokens'], 30)
        self.assertTrue(state['receipts'][-1]['passed'])

    def test_exact_fenced_replacement_skips_model_only_after_verification(self):
        spec = self.spec('wrong_model')
        spec['objective'] = '''Replace this:

```python
    return a - b
```

with:

```python
    return a + b
```

Make exactly this change; do not modify anything else.'''
        state = self.runner.run(spec, self.root, 'exact-local')
        self.assertEqual(state['status'], 'verified_candidate', state)
        self.assertEqual(state['model_tokens'], 0)
        self.assertEqual(state['rounds'], [])
        self.assertEqual(coding_report(state)['agent_model_tokens'], 0)
        self.assertTrue(state['deterministic_prepass']['verified'])
        self.assertEqual([r['passed'] for r in state['receipts']], [False, True])
        self.assertIn('return a - b', (self.root / 'arithmetic.py').read_text())

    def test_failed_exact_prepass_restores_source_and_uses_agent(self):
        spec = self.spec('good')
        spec['objective'] = '''Replace this:

```python
    return a - b
```

with:

```python
    return a * b
```

Make exactly this change; do not modify anything else.'''
        state = self.runner.run(spec, self.root, 'exact-fallback')
        self.assertEqual(state['status'], 'verified_candidate', state)
        self.assertFalse(state['deterministic_prepass']['verified'])
        self.assertEqual(state['model_tokens'], 15)
        self.assertEqual([r['passed'] for r in state['receipts']], [False, False, True])
        self.assertIn('return a + b', Path(state['candidate']).joinpath('arithmetic.py').read_text())

    def test_extra_requirements_leave_exact_task_to_agent(self):
        spec = self.spec('good')
        spec['objective'] = '''Replace this:
```python
    return a - b
```
with:
```python
    return a + b
```
Make exactly this change.'''
        spec['requirements'] = ['Preserve the public API.']
        state = self.runner.run(spec, self.root, 'exact-with-requirements')
        self.assertEqual(state['status'], 'verified_candidate', state)
        self.assertNotIn('deterministic_prepass', state)
        self.assertEqual(state['model_tokens'], 15)

    def test_exact_replacements_require_unique_nonoverlapping_complete_pairs(self):
        prompt = '''Replace this:
```python
x = 1
```
with:
```python
x = 2
```
Make exactly this change.'''
        self.assertEqual(compile_exact_replacements(prompt, 'x = 1\n'), ('x = 2\n', 1))
        self.assertIsNone(compile_exact_replacements(prompt, 'x = 1\nx = 1\n'))
        self.assertIsNone(compile_exact_replacements(prompt.replace('Make exactly this change.', ''), 'x = 1\n'))
        self.assertIsNone(compile_exact_replacements(prompt + '\nReplace this:\n', 'x = 1\n'))

    def test_event_usage_and_tool_surface_are_validated(self):
        valid = {'type':'message_end','message':{'role':'assistant','provider':'zai',
                 'model':'glm-5.3-flash','stopReason':'stop','content':[],
                 'usage':{'input':10,'output':2,'cacheRead':3,'cacheWrite':0,'totalTokens':15}}}
        self.assertEqual(parse_agent_events(json.dumps(valid), 'zai/glm-5.3-flash')['usage']['totalTokens'], 15)
        excerpt = {'type':'tool_execution_start','toolName':'source_excerpt'}
        parsed = parse_agent_events(json.dumps(excerpt)+'\n'+json.dumps(valid), 'zai/glm-5.3-flash')
        self.assertEqual(parsed['tool_calls'], ['source_excerpt'])
        batch = {'type':'tool_execution_start','toolName':'source_edit_batch'}
        parsed = parse_agent_events(json.dumps(batch)+'\n'+json.dumps(valid), 'zai/glm-5.3-flash')
        self.assertEqual(parsed['tool_calls'], ['source_edit_batch'])
        duplicate = {'type':'tool_execution_start','toolName':'source_remove_duplicate'}
        parsed = parse_agent_events(json.dumps(duplicate)+'\n'+json.dumps(valid), 'zai/glm-5.3-flash')
        self.assertEqual(parsed['tool_calls'], ['source_remove_duplicate'])
        broken = json.loads(json.dumps(valid))
        del broken['message']['usage']['cacheRead']
        with self.assertRaisesRegex(StratumError, 'incomplete'):
            parse_agent_events(json.dumps(broken), 'zai/glm-5.3-flash')
        unknown = {'type':'tool_execution_start','toolName':'bash'}
        with self.assertRaisesRegex(StratumError, 'restricted'):
            parse_agent_events(json.dumps(unknown)+'\n'+json.dumps(valid), 'zai/glm-5.3-flash')


if __name__ == '__main__':
    unittest.main()
