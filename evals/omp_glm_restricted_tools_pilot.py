"""Development probe of minimal OMP SDK with standard coding tools."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evals.omp_final_coding_cases import TASKS
from evals.factorial_grader import grade

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.stratum/omp-glm-restricted-tools-pilot'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-glm-restricted-tools-pilot-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-omp-glm-restricted-tools-pilot-results.json'
SYSTEM = ('You are a coding assistant. Work only in task/. Read relevant files, '
          'make the smallest correct change, run a simple check if useful, then finish briefly. '
          'Do not edit files outside task/.')


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    protocol = {'schema': 1, 'kind': 'restricted_sdk_standard_tools_development',
                'model': 'zai/glm-5.3-flash', 'thinking': 'low',
                'system': SYSTEM, 'tools': ['read', 'grep', 'bash', 'edit', 'write'],
                'transport_sha256': sha(ROOT / 'evals/omp_restricted_tools.mjs'),
                'tasks_sha256': sha(ROOT / 'evals/omp_final_coding_cases.py'),
                'task_ids': [t['id'] for t in TASKS],
                'grading': 'Parent-owned hidden cases and unchanged-file gate after each isolated SDK run',
                'baseline': 'Earlier full OMP off arm from omp-glm-final-coding-validation; not a contemporaneous paired run',
                'status': 'Development pilot; one task piloted before this protocol.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != protocol:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, protocol)
    rows = json.loads(REPORT.read_text())['rows'] if REPORT.exists() else []
    done = {r['task'] for r in rows}
    for task in TASKS:
        if task['id'] in done:
            continue
        workspace = BASE / task['id']
        candidate = workspace / 'task'
        candidate.mkdir(parents=True, exist_ok=True)
        for name, body in task['files'].items():
            (candidate / name).write_text(body)
        before = {p.name: sha(p) for p in candidate.iterdir() if p.is_file()}
        request = {'model': 'zai/glm-5.3-flash', 'system': SYSTEM,
                   'prompt': 'Fix task/api.py and any needed task/ helper files. Objective: ' + task['objective'] + ' Preserve run(x).',
                   'tools': protocol['tools'], 'cwd': str(workspace), 'autoApprove': True}
        started = time.monotonic()
        run = subprocess.run(['bun', str(ROOT / 'evals/omp_restricted_tools.mjs')], cwd=ROOT,
                             input=json.dumps(request), capture_output=True, text=True, timeout=150)
        elapsed = round(time.monotonic() - started, 3)
        raw = workspace / 'events.jsonl'
        raw.write_text(run.stdout)
        events = []
        for line in run.stdout.splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        messages = [e['message'] for e in events if e.get('type') == 'message_end'
                    and e.get('message', {}).get('role') == 'assistant']
        usage = {k: sum((m.get('usage') or {}).get(k, 0) for m in messages)
                 for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}
        usage['estimated_cost_usd'] = sum(((m.get('usage') or {}).get('cost') or {}).get('total', 0) for m in messages)
        tools = [e.get('toolName') for e in events if e.get('type') == 'tool_execution_start']
        after = {p.name: sha(p) for p in candidate.iterdir() if p.is_file()}
        changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
        verdict = grade(task, candidate, 'heldout')
        valid = bool(messages) and all(m.get('provider') == 'zai' and m.get('model') == 'glm-5.3-flash' for m in messages)
        row = {'task': task['id'], 'success': valid and run.returncode == 0 and
               set(changed).issubset(set(task['writable'])) and verdict['passed'] and
               messages[-1].get('stopReason') == 'stop', 'heldout': verdict['outcomes'],
               'changed': changed, 'usage': usage, 'provider_turns': len(messages),
               'tools': tools, 'elapsed_seconds': elapsed, 'exit_code': run.returncode,
               'stderr_tail': run.stderr[-500:], 'raw': str(raw.relative_to(ROOT))}
        rows.append(row)
        save(REPORT, {'protocol': str(PROTOCOL.relative_to(ROOT)), 'rows': rows})
        print(json.dumps({'task': task['id'], 'success': row['success'],
                          'tokens': usage['totalTokens'], 'time': elapsed}), flush=True)


if __name__ == '__main__':
    main()
