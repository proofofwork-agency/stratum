"""Frozen native OMP retrieval-tool comparison; one attempt per arm/task."""
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / '.stratum' / 'omp-astra-pair-v3'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-astra-pair-v3-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-omp-astra-pair-v3-results.json'
SYSTEM = 'Answer from source evidence using an available search tool. Keep the final answer short. Do not modify files.'
TASKS = [
    {'id': 'fix-preflight', 'prompt': 'In stratum/oracle/fix.py, which Docker run flags in _preflight disable image pulling, networking, and writes to the container root filesystem? Reply with only the three flags.', 'must': ['--pull=never', '--network=none', '--read-only']},
    {'id': 'compiler-witness', 'prompt': 'In stratum/compiler.py, what exact expression sets witness_cap in research? Reply with only that expression.', 'must': ['min(1000, budget // 4)']},
    {'id': 'adapter-cwd', 'prompt': 'In stratum/coding.py, which variable is passed as the working directory when the model adapter command runs? Reply with only the variable name.', 'must': ['directory']},
    {'id': 'docker-security', 'prompt': 'In stratum/oracle/docker_verify.py, which two Docker run flags disable privilege escalation and limit the number of processes? Reply with only the two flags.', 'must': ['--security-opt=no-new-privileges', '--pids-limit=64']},
    {'id': 'catalog-commands', 'prompt': 'In stratum/cli.py, which two subcommands define a required --catalog argument? Reply with only the two command names.', 'must': ['code', 'fix']},
]
ORDER = [(t['id'], a) for t, arms in zip(TASKS, [('off', 'on'), ('on', 'off'), ('off', 'on'), ('on', 'off'), ('off', 'on')]) for a in arms]


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def prepare():
    definition = {'schema': 1, 'kind': 'native_omp_astra_retrieval_pair_xdev',
                  'model': 'openai-codex/gpt-6-astra', 'thinking': 'high',
                  'omp_version': '18.2.9', 'plugin_sha256': '463b42efd949ee3a7f1d924e185ef34f2215171a3ff50d5c3ddca6b74b2d454d', 'system_prompt': SYSTEM,
                  'on': 'native Stratum plugin research/expand plus OMP read, with xd:// compact tool mounting; grep disabled',
                  'off': 'read and grep built-in tools only; extension disabled',
                  'tasks': TASKS, 'order': ORDER,
                  'grading': 'Exact required strings in final answer; every failed or errored run retained',
                  'cache': 'Observed provider cache receipts; no controlled cache flush',
                  'primary': 'Correct tasks, all-attempt reported total tokens and estimated cost, tool turns, and wall time per paired task.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != definition:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, definition)
    DIR.mkdir(parents=True, exist_ok=True)
    db = DIR / 'evidence.sqlite'
    subprocess.run([str(ROOT / '.venv/bin/python'), '-m', 'stratum', '--db', str(db),
                    'index', 'omp-astra', str(ROOT / 'stratum')], cwd=ROOT,
                   check=True, stdout=subprocess.DEVNULL)
    return db


def run(task, arm, db):
    env = os.environ.copy()
    env.update(STRATUM_DB=str(db), STRATUM_SCOPES='omp-astra', STRATUM_MAX_BUDGET='4000',
               STRATUM_METER='utf8_bytes', STRATUM_SEMANTIC='0',
               STRATUM_PYTHON=str(ROOT / '.venv/bin/python'))
    cmd = ['omp', '--no-extensions', '--no-skills', '--no-rules', '--no-title', '--no-session',
           '--system-prompt', SYSTEM, '--model', 'openai-codex/gpt-6-astra',
           '--thinking', 'high', '--mode', 'json', '--max-time', '2m', '-p', task['prompt']]
    if arm == 'on':
        cmd += ['--tools', 'read,stratum_research,stratum_expand', '-e', str(ROOT / 'integrations/omp.ts')]
    else:
        cmd += ['--tools', 'read,grep']
    start = time.monotonic()
    p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=145)
    elapsed = time.monotonic() - start
    raw = DIR / f"{task['id']}-{arm}.jsonl"
    raw.write_text(p.stdout)
    events = []
    for line in p.stdout.splitlines():
        try: events.append(json.loads(line))
        except json.JSONDecodeError: pass
    messages = [e['message'] for e in events if e.get('type') == 'message_end' and e.get('message', {}).get('role') == 'assistant']
    tools = [e.get('toolName') for e in events if e.get('type') == 'tool_execution_start']
    text = '\n'.join(c.get('text', '') for m in messages for c in m.get('content', []) if c.get('type') == 'text')
    errors = [m.get('errorMessage') for m in messages if m.get('stopReason') == 'error']
    valid = bool(messages) and all(m.get('provider') == 'openai-codex' and m.get('model') == 'gpt-6-astra' for m in messages)
    usage = {k: sum((m.get('usage') or {}).get(k, 0) for m in messages) for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}
    usage['estimated_cost_usd'] = sum(((m.get('usage') or {}).get('cost') or {}).get('total', 0) for m in messages)
    return {'task': task['id'], 'arm': arm, 'valid_model': valid,
            'success': valid and not errors and messages[-1].get('stopReason') == 'stop' and all(s in text for s in task['must']),
            'answer': text, 'errors': errors, 'tools': tools, 'provider_turns': len(messages),
            'usage': usage, 'elapsed_seconds': round(elapsed, 3), 'exit_code': p.returncode,
            'raw': str(raw.relative_to(ROOT)), 'stderr_tail': p.stderr[-500:]}


def main():
    db = prepare()
    receipt = json.loads(REPORT.read_text()) if REPORT.exists() else {'rows': []}
    done = {(r['task'], r['arm']) for r in receipt['rows']}
    for task_id, arm in ORDER:
        if (task_id, arm) in done: continue
        task = next(t for t in TASKS if t['id'] == task_id)
        print(json.dumps({'start': task_id, 'arm': arm}), flush=True)
        row = run(task, arm, db)
        receipt['rows'].append(row)
        receipt['protocol'] = str(PROTOCOL.relative_to(ROOT))
        save(REPORT, receipt)
        print(json.dumps({'end': task_id, 'arm': arm, 'success': row['success'],
                          'tools': row['tools'], 'tokens': row['usage']['totalTokens'],
                          'cost': row['usage']['estimated_cost_usd'], 'elapsed': row['elapsed_seconds'],
                          'errors': row['errors']}), flush=True)
        if row['errors'] and any('quota' in str(e).lower() or '402' in str(e) or 'rate limit' in str(e).lower() for e in row['errors']):
            print('Provider limit encountered; remaining attempts not started.', flush=True)
            break


if __name__ == '__main__':
    main()
