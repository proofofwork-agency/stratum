"""Frozen small native OMP GPT-6 Sol plugin on/off comparison.

Run after standalone product gate. Retain failed calls and every provider receipt.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / '.stratum' / 'omp-sol-pair'
PROTOCOL = ROOT / 'docs' / 'audits' / '2026-09-23-omp-sol-pair-protocol.json'
REPORT = ROOT / 'docs' / 'audits' / '2026-09-23-omp-sol-pair-results.json'
PACKAGE = Path.home() / '.bun/install/global/node_modules/@oh-my-pi/pi-coding-agent'
TASKS = [
    {'id': 'fix-preflight', 'prompt': 'In stratum/oracle/fix.py, which three Docker run flags in _preflight disable image pulling, networking, and writes to the container root filesystem? Reply with only the three flags.', 'must': ['--pull=never', '--network=none', '--read-only']},
    {'id': 'compiler-witness', 'prompt': 'In stratum/compiler.py, what exact expression sets witness_cap in research? Reply with only the expression.', 'must': ['min(1000, budget // 4)']},
    {'id': 'adapter-cwd', 'prompt': 'In stratum/coding.py, which directory is passed as cwd when the model adapter command runs? Reply with the variable name only.', 'must': ['directory']},
]
ORDER = [(task['id'], arm) for task, arms in zip(TASKS, [('off', 'on'), ('on', 'off'), ('off', 'on')]) for arm in arms]
SYSTEM = 'Answer the user using the available file search tools. Read source evidence before answering. Keep the final answer short. Do not modify files.'


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + '\n')


def prepare():
    STATE.mkdir(parents=True, exist_ok=True)
    protocol = {'schema': 1, 'kind': 'native_omp_model_plugin_pair',
                'model': 'openrouter/openai/gpt-6-sol', 'omp_version': '18.2.0',
                'thinking': 'low', 'max_output_tokens': 2048,
                'same_tools': 'read,grep', 'system_prompt': SYSTEM,
                'provider_cache': 'observed, not controlled',
                'tasks': TASKS, 'order': ORDER,
                'failure_policy': 'No retries or substitutions; retain errors and incomplete usage.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != protocol:
        raise RuntimeError('Frozen protocol changed')
    write(PROTOCOL, protocol)
    db = STATE / 'evidence.sqlite'
    subprocess.run([str(ROOT / '.venv/bin/python'), '-m', 'stratum', '--db', str(db), 'index',
                    'omp-sol', str(ROOT / 'stratum')], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    return db


def run_task(task, arm, db):
    env = os.environ.copy()
    env.update(PI_CODING_AGENT_DIR=str(ROOT / '.stratum/omp-openrouter-sol-agent'),
               STRATUM_DB=str(db), STRATUM_SCOPES='omp-sol',
               STRATUM_MAX_BUDGET='4000', STRATUM_METER='utf8_bytes',
               STRATUM_SEMANTIC='0', STRATUM_PYTHON=str(ROOT / '.venv/bin/python'))
    args = ['omp', '--no-extensions', '--no-skills', '--no-rules', '--no-title', '--no-session',
            '--tools', 'read,grep', '--system-prompt', SYSTEM,
            '--model', 'openrouter/openai/gpt-6-sol', '--thinking', 'low',
            '--mode', 'json', '--max-time', '2m', '-p', task['prompt']]
    if arm == 'on':
        args += ['-e', str(ROOT / 'integrations/omp.ts')]
    started = time.monotonic()
    proc = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, timeout=145)
    elapsed = time.monotonic() - started
    raw = STATE / (task['id'] + '-' + arm + '.jsonl')
    raw.write_text(proc.stdout)
    messages, tools = [], []
    for line in proc.stdout.splitlines():
        try: event = json.loads(line)
        except json.JSONDecodeError: continue
        if event.get('type') == 'message_end':
            msg = event.get('message', {})
            if msg.get('role') == 'assistant': messages.append(msg)
        if event.get('type') in ('tool_execution_start', 'tool_execution_end'):
            tools.append({'type': event['type'], 'toolName': event.get('toolName')})
    text = '\n'.join(c.get('text', '') for m in messages for c in m.get('content', []) if c.get('type') == 'text')
    valid_model = bool(messages) and all(m.get('provider') == 'openrouter' and m.get('model') == 'openai/gpt-6-sol' for m in messages)
    succeeded = valid_model and messages[-1].get('stopReason') == 'stop' and all(s in text for s in task['must'])
    totals = {k: sum((m.get('usage') or {}).get(k, 0) for m in messages) for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}
    totals['cost'] = sum(((m.get('usage') or {}).get('cost') or {}).get('total', 0) for m in messages)
    return {'task': task['id'], 'arm': arm, 'exit_code': proc.returncode,
            'elapsed_seconds': round(elapsed, 3), 'model_valid': valid_model,
            'success': succeeded, 'answer': text, 'usage': totals,
            'assistant_messages': len(messages), 'tool_events': tools,
            'error': next((m.get('errorMessage') for m in messages if m.get('stopReason') == 'error'), None),
            'raw': str(raw.relative_to(ROOT)), 'stderr_tail': proc.stderr[-1000:]}


def main():
    db = prepare()
    prior = json.loads(REPORT.read_text()) if REPORT.exists() else {'rows': []}
    done = {(r['task'], r['arm']) for r in prior['rows']}
    for task_id, arm in ORDER:
        if (task_id, arm) in done: continue
        task = next(t for t in TASKS if t['id'] == task_id)
        print(json.dumps({'start': task_id, 'arm': arm}), flush=True)
        row = run_task(task, arm, db)
        prior['rows'].append(row)
        prior['protocol'] = str(PROTOCOL.relative_to(ROOT))
        write(REPORT, prior)
        print(json.dumps({'end': task_id, 'arm': arm, 'success': row['success'], 'error': row['error'], 'usage': row['usage']}), flush=True)
        if row['error'] and ('402 ' in row['error'] or 'insufficient' in row['error'].lower()):
            print('Provider credit limit reached; preserving partial paired run.', flush=True)
            break


if __name__ == '__main__':
    main()
