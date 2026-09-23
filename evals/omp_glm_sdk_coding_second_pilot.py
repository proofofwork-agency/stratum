"""Frozen new-task comparison: OMP agent versus Stratum direct adapter.

Both routes receive the same task files and public smoke test. Hidden cases
remain in this parent-owned evaluator and are applied after each run.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evals.omp_new_coding_cases import TASKS
from evals.factorial_grader import grade

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.stratum/omp-glm-sdk-coding-second-pilot'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-glm-sdk-coding-second-pilot-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-omp-glm-sdk-coding-second-pilot-results.json'
ORDER = [(t['id'], a) for i, t in enumerate(TASKS)
         for a in (('off', 'on') if i % 2 == 0 else ('on', 'off'))]
SYSTEM = 'Edit only task/ source files to satisfy the objective. You may run python task/smoke.py. Do not edit smoke.py. Keep run(x) and final answer short.'


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def smoke_file(task):
    return ('import json\nfrom api import run\n'
            'cases = json.loads(' + repr(json.dumps(task['smoke'])) + ')\n'
            'for case in cases:\n'
            '    actual = run(case["input"])\n'
            '    assert actual == case["expected"], (actual, case["expected"])\n')


def prepare():
    protocol = {'schema': 1, 'kind': 'restricted_sdk_second_development_coding_pilot',
                'model': 'zai/glm-5.3-flash', 'thinking': 'low', 'omp_version': '18.2.9',
                'task_file_sha256': sha(ROOT / 'evals/omp_new_coding_cases.py'),
                'adapter_sha256': sha(ROOT / 'stratum/omp_adapter.py'),
                'sdk_transport_sha256': sha(ROOT / 'stratum/omp_direct.mjs'),
                'coding_sha256': sha(ROOT / 'stratum/coding.py'),
                'grader_sha256': sha(ROOT / 'evals/factorial_grader.py'),
                'tasks': [{k: t[k] for k in ('id', 'objective', 'files', 'writable', 'smoke')} for t in TASKS],
                'order': ORDER, 'system_prompt_off': SYSTEM,
                'on': 'stratum code + restricted OMP SDK direct adapter --review and require_edit; max two model rounds; parent Docker smoke oracle',
                'off': 'OMP read,bash,edit,write with visible same smoke.py; up to 3m',
                'grading': 'After each run, parent applies hidden cases and exact unchanged-file gate',
                'primary': 'All-attempt total tokens at unchanged verified hidden success; sum elapsed and model turns also reported.',
                'cache': 'Provider cache uncontrolled; report cached tokens separately.',
                'scope': 'Six new authored Python JSON-callable functions. Not external repository work.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != protocol:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, protocol)
    for task in TASKS:
        for arm in ('on', 'off'):
            workspace = BASE / task['id'] / arm
            candidate = workspace / 'task'
            candidate.mkdir(parents=True, exist_ok=True)
            files = {**task['files'], 'smoke.py': smoke_file(task)}
            for name, body in files.items():
                path = candidate / name
                if not path.exists():
                    path.write_text(body)
                elif path.read_text() != body and not (REPORT.exists() and any(
                        r['task'] == task['id'] and r['arm'] == arm
                        for r in json.loads(REPORT.read_text())['rows'])):
                    raise RuntimeError('Candidate changed before run')


def event_usage(events):
    messages = [e['message'] for e in events if e.get('type') == 'message_end'
                and e.get('message', {}).get('role') == 'assistant']
    usage = {k: sum((m.get('usage') or {}).get(k, 0) for m in messages)
             for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}
    usage['estimated_cost_usd'] = sum(((m.get('usage') or {}).get('cost') or {}).get('total', 0) for m in messages)
    return messages, usage


def run_off(task):
    workspace = BASE / task['id'] / 'off'
    candidate = workspace / 'task'
    before = {p.name: sha(p) for p in candidate.iterdir() if p.is_file()}
    prompt = f'Fix task/api.py and any needed task/ helper files. Objective: {task["objective"]} Preserve run(x). Public smoke test: python task/smoke.py. Do not modify task/smoke.py or files outside task/.'
    cmd = ['omp', '--no-extensions', '--no-skills', '--no-rules', '--no-title', '--no-session',
           '--system-prompt', SYSTEM, '--model', 'zai/glm-5.3-flash', '--thinking', 'low',
           '--mode', 'json', '--approval-mode', 'yolo', '--max-time', '3m', '-p', prompt,
           '--tools', 'read,bash,edit,write']
    started = time.monotonic()
    p = subprocess.run(cmd, cwd=workspace, capture_output=True, text=True, timeout=205)
    elapsed = round(time.monotonic() - started, 3)
    raw = workspace / 'events.jsonl'
    raw.write_text(p.stdout)
    events = []
    for line in p.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    messages, usage = event_usage(events)
    after = {p.name: sha(p) for p in candidate.iterdir() if p.is_file()}
    changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
    verdict = grade(task, candidate, 'heldout')
    valid = bool(messages) and all(m.get('provider') == 'zai' and m.get('model') == 'glm-5.3-flash' for m in messages)
    return {'task': task['id'], 'arm': 'off', 'success': valid and p.returncode == 0 and
            set(changed).issubset(task['writable']) and verdict['passed'] and messages[-1].get('stopReason') == 'stop',
            'heldout': verdict['outcomes'], 'changed': changed, 'usage': usage,
            'provider_turns': len(messages), 'elapsed_seconds': elapsed, 'exit_code': p.returncode,
            'raw': str(raw.relative_to(ROOT)), 'tool_calls': [e.get('toolName') for e in events if e.get('type') == 'tool_execution_start']}


def run_on(task):
    workspace = BASE / task['id'] / 'on'
    source = workspace / 'task'
    catalog = workspace / 'catalog.json'
    catalog.write_text(json.dumps({'module': 'api', 'function': 'run',
                                   'cases': [{'args': [c['input']], 'kwargs': {}, 'expected': c['expected']}
                                             for c in task['smoke']]}))
    spec = workspace / 'spec.json'
    spec.write_text(json.dumps({'objective': task['objective'], 'writable': task['writable'],
                                'adapter': [sys.executable, '-I', str(ROOT / 'stratum/omp_adapter.py'), '--review'],
                                'budget': 5000, 'max_rounds': 2, 'timeout': 145, 'deadline': 360,
                                'failure_context': True, 'require_edit': True}))
    cmd = [str(ROOT / '.venv/bin/python'), '-m', 'stratum', '--db', str(workspace / 'state.sqlite'),
           'code', str(spec), '--root', str(source), '--run', task['id'],
           '--catalog', str(catalog), '--oracle-timeout', '60']
    started = time.monotonic()
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=370)
    elapsed = round(time.monotonic() - started, 3)
    (workspace / 'stdout.json').write_text(p.stdout)
    (workspace / 'stderr.txt').write_text(p.stderr)
    try:
        state = json.loads(p.stdout)
    except json.JSONDecodeError:
        state = {}
    candidate = Path(state['candidate']) if 'candidate' in state else source
    verdict = grade(task, candidate, 'heldout')
    event_files = sorted((workspace / 'coding-runs').rglob('omp-events-*.jsonl'))
    events = []
    for event_file in event_files:
        for line in event_file.read_text().splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    messages, usage = event_usage(events)
    return {'task': task['id'], 'arm': 'on', 'success': state.get('status') == 'verified_candidate' and verdict['passed'],
            'heldout': verdict['outcomes'], 'status': state.get('status'), 'usage': usage,
            'provider_turns': len(messages), 'elapsed_seconds': elapsed, 'exit_code': p.returncode,
            'raw': [str(q.relative_to(ROOT)) for q in event_files],
            'state': str((workspace / 'stdout.json').relative_to(ROOT)), 'error': state.get('error')}


def main():
    prepare()
    receipt = json.loads(REPORT.read_text()) if REPORT.exists() else {'rows': []}
    done = {(r['task'], r['arm']) for r in receipt['rows']}
    for task_id, arm in ORDER:
        if (task_id, arm) in done:
            continue
        task = next(t for t in TASKS if t['id'] == task_id)
        print(json.dumps({'start': task_id, 'arm': arm}), flush=True)
        row = run_on(task) if arm == 'on' else run_off(task)
        receipt['rows'].append(row)
        receipt['protocol'] = str(PROTOCOL.relative_to(ROOT))
        save(REPORT, receipt)
        print(json.dumps({'end': task_id, 'arm': arm, 'success': row['success'],
                          'tokens': row['usage']['totalTokens'], 'elapsed': row['elapsed_seconds']}), flush=True)


if __name__ == '__main__':
    main()
