"""Parent-owned fixture assertions; candidate subprocess returns values only.

Expected values, JUnit writing and pass/fail decisions stay outside the candidate
interpreter. This is NOT OS containment: same-user hostile code is out of scope.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

from stratum.core import dump
from stratum.workflow import command

PY_DRIVER = '''import json, sys, traceback
sys.path.insert(0, '.')
inputs = json.load(sys.stdin)
try:
    from api import run
    answers = []
    for value in inputs:
        try: answers.append({'value': run(value)})
        except Exception as exc: answers.append({'error': type(exc).__name__, 'trace': traceback.format_exc()})
    print(json.dumps(answers, allow_nan=False))
except Exception as exc:
    print(json.dumps([{'error': type(exc).__name__, 'trace': traceback.format_exc()} for _ in inputs]))
'''
TS_DRIVER = '''import {pathToFileURL} from 'node:url';
let raw=''; for await (const s of process.stdin) raw+=s;
const inputs=JSON.parse(raw), answers=[];
try {
  const {run}=await import(pathToFileURL(process.cwd()+'/api.ts').href);
  for (const value of inputs) {
    try { answers.push({value: await run(value)}); }
    catch(e) { answers.push({error:e.name,trace:e.stack}); }
  }
} catch(e) { for(const value of inputs) answers.push({error:e.name,trace:e.stack}); }
console.log(JSON.stringify(answers));
'''


def grade(task, root, stage):
    checks = task[stage]
    argv = ([sys.executable, '-B', '-c', PY_DRIVER] if task['language'] == 'python' else
            [shutil.which('node') or 'node', '--disable-warning=ExperimentalWarning', '--input-type=module', '-e', TS_DRIVER])
    # No credentials, expected answers, reference implementation or test program
    # go into the candidate process environment or its stdin.
    env = {k: v for k, v in os.environ.items() if k in {'PATH', 'SYSTEMROOT', 'LANG', 'LC_ALL', 'TMPDIR'}}
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    raw = command(argv, root, 8, dump([c['input'] for c in checks]), env=env)
    try:
        values = json.loads(raw['stdout'])
        valid = (raw['exit_code'] == 0 and not raw['timed_out'] and not raw['output_limit_exceeded']
                 and isinstance(values, list) and len(values) == len(checks))
    except ValueError:
        valid, values = False, []
    outcomes = []
    for index, check in enumerate(checks):
        actual = values[index] if valid else None
        expected = {'error': check['error']} if 'error' in check else {'value': check['expected']}
        comparable = ({k: v for k, v in actual.items() if k != 'trace'} if isinstance(actual, dict) else None)
        # Canonical JSON comparison distinguishes booleans from integers.
        passed = comparable is not None and dump(comparable) == dump(expected)
        diagnostic = '' if passed else ('Acceptance value mismatch' if valid else 'Candidate process failed or returned malformed output')
        if isinstance(actual, dict) and isinstance(actual.get('trace'), str):
            diagnostic += '\n' + actual['trace'][-2000:]
        outcomes.append({'passed': passed, 'diagnostic': diagnostic})
    return {'passed': all(o['passed'] for o in outcomes), 'outcomes': outcomes,
            'latency_ms': raw['latency_ms'], 'process': raw,
            'trust': 'parent-owned assertions; same-user host execution, not adversarial containment'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('catalog', type=Path)
    parser.add_argument('task')
    parser.add_argument('report', type=Path)
    args = parser.parse_args()
    task = next(t for t in json.loads(args.catalog.read_text())['tasks'] if t['id'] == args.task)
    result = grade(task, Path.cwd(), 'smoke')
    suite = ET.Element('testsuite')
    for i, outcome in enumerate(result['outcomes']):
        node = ET.SubElement(suite, 'testcase', name=f'smoke-{i}')
        if not outcome['passed']:
            ET.SubElement(node, 'failure').text = outcome['diagnostic']
    # Written by the parent after the candidate process has exited.
    ET.ElementTree(suite).write(args.report)
    raise SystemExit(0 if result['passed'] else 1)


if __name__ == '__main__':
    main()
