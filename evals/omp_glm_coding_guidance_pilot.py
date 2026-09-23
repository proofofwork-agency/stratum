"""Isolated OMP edit benchmark; parent grades hidden cases after each run."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evals.factorial_cases import TASKS
from evals.factorial_grader import grade

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.stratum/omp-glm-coding-guidance-pilot'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-glm-coding-guidance-pilot-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-omp-glm-coding-guidance-pilot-results.json'
IDS = ['py-cursor', 'py-retry-policy']
SELECTED = [next(t for t in TASKS if t['id'] == name) for name in IDS]
ORDER = [(t['id'], arm) for i, t in enumerate(SELECTED) for arm in (('off', 'on') if i % 2 == 0 else ('on', 'off'))]
SYSTEM = 'Edit only files in task/ to meet the objective. Preserve run(x). Keep the final answer short.'


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prompt(task):
    return f"Fix task/api.py and any needed task/ helper files. Objective: {task['objective']} Preserve run(x). Do not modify files outside task/."


def prepare():
    definition = {'schema': 1, 'kind': 'omp_glm_coding_guidance_development_pilot',
                  'model': 'zai/glm-5.3-flash', 'thinking': 'low', 'omp_version': '18.2.9',
                  'system_prompt': SYSTEM, 'tasks': [{k: t[k] for k in ('id', 'language', 'objective', 'files', 'writable')}
                                                   for t in SELECTED], 'order': ORDER,
                  'on': 'OMP read/grep/edit plus Stratum tools and source prefetch',
                  'off': 'OMP read/grep/edit only',
                  'plugin_sha256': sha(ROOT / 'integrations/omp-prefetch.ts'),
                  'core_sha256': {p: sha(ROOT / p) for p in ['integrations/bridge.mjs', 'stratum/locate.py', 'stratum/cli.py']},
                  'grading': 'Parent-owned heldout cases from evals/factorial_cases.py, exact unchanged-file gate, all attempts retained; two Python and two TypeScript tasks',
                  'primary': 'Verified task success and all-attempt reported total tokens; also cost and wall time.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != definition:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, definition)
    for task in SELECTED:
        for arm in ('off', 'on'):
            workspace = BASE / task['id'] / arm
            candidate = workspace / 'task'
            candidate.mkdir(parents=True, exist_ok=True)
            expected = set(task['files'])
            if set(p.name for p in candidate.iterdir() if p.is_file()) - expected:
                raise RuntimeError('Unexpected candidate files from earlier run')
            for name, body in task['files'].items():
                path = candidate / name
                if not path.exists():
                    path.write_text(body)
            if arm == 'on':
                db = workspace / 'evidence.sqlite'
                subprocess.run([str(ROOT / '.venv/bin/python'), '-m', 'stratum', '--db', str(db),
                                'index', 'task', str(candidate)], cwd=ROOT, check=True,
                               stdout=subprocess.DEVNULL)


def run(task, arm):
    workspace = BASE / task['id'] / arm
    candidate = workspace / 'task'
    before = {p.name: sha(p) for p in candidate.iterdir() if p.is_file()}
    env = os.environ.copy()
    env.update(STRATUM_DB=str(workspace / 'evidence.sqlite'), STRATUM_SCOPES='task', STRATUM_MAX_BUDGET='4000',
               STRATUM_METER='utf8_bytes', STRATUM_SEMANTIC='0',
               STRATUM_PYTHON=str(ROOT / '.venv/bin/python'), STRATUM_CONTEXT_ELIDE='0',
               STRATUM_EDIT_PREFETCH='1', STRATUM_EDIT_GUIDANCE='1')
    cmd = ['omp', '--no-extensions', '--no-skills', '--no-rules', '--no-title', '--no-session',
           '--system-prompt', SYSTEM, '--model', 'zai/glm-5.3-flash', '--thinking', 'low',
           '--mode', 'json', '--approval-mode', 'yolo', '--max-time', '3m', '-p', prompt(task)]
    if arm == 'on':
        cmd += ['--tools', 'read,grep,edit,stratum_research,stratum_expand,stratum_locate',
                '-e', str(ROOT / 'integrations/omp-prefetch.ts')]
    else:
        cmd += ['--tools', 'read,grep,edit']
    started = time.monotonic()
    p = subprocess.run(cmd, cwd=workspace, env=env, capture_output=True, text=True, timeout=205)
    elapsed = round(time.monotonic() - started, 3)
    raw = workspace / 'events.jsonl'
    raw.write_text(p.stdout)
    events = []
    for line in p.stdout.splitlines():
        try: events.append(json.loads(line))
        except json.JSONDecodeError: pass
    messages = [e['message'] for e in events if e.get('type') == 'message_end' and e.get('message', {}).get('role') == 'assistant']
    answer = '\n'.join(c.get('text', '') for m in messages for c in m.get('content', []) if c.get('type') == 'text')
    usage = {k: sum((m.get('usage') or {}).get(k, 0) for m in messages) for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}
    usage['estimated_cost_usd'] = sum(((m.get('usage') or {}).get('cost') or {}).get('total', 0) for m in messages)
    after = {p.name: sha(p) for p in candidate.iterdir() if p.is_file()}
    changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
    writable = set(task['writable'])
    gate = set(changed).issubset(writable)
    verdict = grade(task, candidate, 'heldout')
    valid = bool(messages) and all(m.get('provider') == 'zai' and m.get('model') == 'glm-5.3-flash' for m in messages)
    return {'task': task['id'], 'arm': arm, 'valid_model': valid,
            'success': valid and gate and verdict['passed'] and messages[-1].get('stopReason') == 'stop',
            'heldout_passed': verdict['passed'], 'heldout_outcomes': verdict['outcomes'],
            'write_gate': gate, 'changed': changed, 'answer': answer,
            'tools': [e.get('toolName') for e in events if e.get('type') == 'tool_execution_start'],
            'provider_turns': len(messages), 'usage': usage, 'elapsed_seconds': elapsed,
            'exit_code': p.returncode, 'raw': str(raw.relative_to(ROOT)), 'stderr_tail': p.stderr[-500:]}


def main():
    prepare()
    receipt = json.loads(REPORT.read_text()) if REPORT.exists() else {'rows': []}
    done = {(r['task'], r['arm']) for r in receipt['rows']}
    for task_id, arm in ORDER:
        if (task_id, arm) in done: continue
        task = next(t for t in SELECTED if t['id'] == task_id)
        print(json.dumps({'start': task_id, 'arm': arm}), flush=True)
        row = run(task, arm)
        receipt['rows'].append(row)
        receipt['protocol'] = str(PROTOCOL.relative_to(ROOT))
        save(REPORT, receipt)
        print(json.dumps({'end': task_id, 'arm': arm, 'success': row['success'],
                          'tokens': row['usage']['totalTokens'], 'tools': row['tools'],
                          'elapsed': row['elapsed_seconds']}), flush=True)


if __name__ == '__main__':
    main()
