"""Frozen cross-repository OMP retrieval comparison; one attempt per arm/task."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
DIR = ROOT / '.stratum' / 'omp-glm-prefetch-validation-pair'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-glm-prefetch-validation-pair-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-omp-glm-prefetch-validation-pair-results.json'
SYSTEM = 'Answer from source evidence using an available search tool. Keep the final answer short. Do not modify files.'
TASKS = json.loads((ROOT / 'evals/omp_glm_prefetch_validation_tasks.json').read_text())
ORDER = [(t['id'], a) for i, t in enumerate(TASKS) for a in (('off', 'on') if i % 2 == 0 else ('on', 'off'))]


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def prepare():
    sources = {'stratum': ROOT / 'stratum', 'pi': WORKSPACE / 'pi', 'omp': WORKSPACE / 'oh-my-pi'}
    for task in TASKS:
        source = sources[task['scope']] / (task['path'].removeprefix('stratum/') if task['scope'] == 'stratum' else task['path'])
        body = source.read_text()
        if not task['id'].startswith('find-') and not all(needle in body for needle in task['must']):
            raise RuntimeError(f"Fixture not present: {task['id']}")
    definition = {'schema': 1, 'kind': 'native_omp_glm_prefetch_validation_pair_source_only',
                  'model': 'zai/glm-5.3-flash', 'thinking': 'low',
                  'omp_version': '18.2.9', 'plugin_sha256': hashlib.sha256((ROOT / 'integrations/omp-prefetch.ts').read_bytes()).hexdigest(),
                  'core_sha256': {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in ['integrations/bridge.mjs', 'stratum/locate.py', 'stratum/cli.py']},
                  'system_prompt': SYSTEM, 'workspace': str(WORKSPACE),
                  'on': 'OMP read/grep plus Stratum research/expand/locate and pre-turn extractive source prefetch',
                  'off': 'OMP read and grep built-ins only; extension disabled',
                  'sources': {k: str(v) for k, v in sources.items()},
                  'source_sha256': {t['id']: hashlib.sha256((sources[t['scope']] / (t['path'].removeprefix('stratum/') if t['scope'] == 'stratum' else t['path'])).read_bytes()).hexdigest() for t in TASKS},
                  'tasks': TASKS, 'order': ORDER, 'task_file_sha256': hashlib.sha256((ROOT / 'evals/omp_glm_prefetch_validation_tasks.json').read_bytes()).hexdigest(),
                  'grading': 'Exact required strings in final answer; every attempt retained',
                  'cache': 'Observed provider cache receipts; no controlled cache flush',
                  'primary': 'Correct tasks and all-attempt reported total tokens; also input+output, estimated cost, tool turns and wall time.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != definition:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, definition)
    DIR.mkdir(parents=True, exist_ok=True)
    db = DIR / 'evidence.sqlite'
    for scope, source in sources.items():
        subprocess.run([str(ROOT / '.venv/bin/python'), '-m', 'stratum', '--db', str(db), 'index', scope, str(source)],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    return db


def run(task, arm, db):
    env = os.environ.copy()
    env.update(STRATUM_DB=str(db), STRATUM_SCOPES='stratum,pi,omp', STRATUM_MAX_BUDGET='4000',
               STRATUM_METER='utf8_bytes', STRATUM_SEMANTIC='0', STRATUM_PYTHON=str(ROOT / '.venv/bin/python'), STRATUM_PREFETCH_PREFIXES='{"oh-my-pi":"omp"}')
    cmd = ['omp', '--no-extensions', '--no-skills', '--no-rules', '--no-title', '--no-session',
           '--system-prompt', SYSTEM, '--model', 'zai/glm-5.3-flash', '--thinking', 'low',
           '--mode', 'json', '--max-time', '2m', '-p', task['prompt']]
    if arm == 'on':
        cmd += ['--tools', 'read,grep,stratum_research,stratum_expand,stratum_locate', '-e', str(ROOT / 'integrations/omp-prefetch.ts')]
    else:
        cmd += ['--tools', 'read,grep']
    start = time.monotonic()
    p = subprocess.run(cmd, cwd=WORKSPACE, env=env, capture_output=True, text=True, timeout=145)
    elapsed = time.monotonic() - start
    raw = DIR / f"{task['id']}-{arm}.jsonl"
    raw.write_text(p.stdout)
    events = []
    for line in p.stdout.splitlines():
        try: events.append(json.loads(line))
        except json.JSONDecodeError: pass
    messages = [e['message'] for e in events if e.get('type') == 'message_end' and e.get('message', {}).get('role') == 'assistant']
    tools = [e.get('toolName') for e in events if e.get('type') == 'tool_execution_start']
    answer = '\n'.join(c.get('text', '') for m in messages for c in m.get('content', []) if c.get('type') == 'text')
    errors = [m.get('errorMessage') for m in messages if m.get('stopReason') == 'error']
    valid = bool(messages) and all(m.get('provider') == 'zai' and m.get('model') == 'glm-5.3-flash' for m in messages)
    usage = {k: sum((m.get('usage') or {}).get(k, 0) for m in messages) for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}
    usage['estimated_cost_usd'] = sum(((m.get('usage') or {}).get('cost') or {}).get('total', 0) for m in messages)
    return {'task': task['id'], 'arm': arm, 'valid_model': valid,
            'success': valid and not errors and messages[-1].get('stopReason') == 'stop' and all(s in answer for s in task['must']),
            'answer': answer, 'errors': errors, 'tools': tools, 'provider_turns': len(messages),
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
        print(json.dumps({'end': task_id, 'arm': arm, 'success': row['success'], 'tools': row['tools'],
                          'tokens': row['usage']['totalTokens'], 'cost': row['usage']['estimated_cost_usd'],
                          'elapsed': row['elapsed_seconds'], 'errors': row['errors']}), flush=True)
        if row['errors'] and any('quota' in str(e).lower() or '402' in str(e) or 'rate limit' in str(e).lower() for e in row['errors']):
            print('Provider limit encountered; remaining attempts not started.', flush=True)
            break


if __name__ == '__main__':
    main()
