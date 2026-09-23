"""Development check of the one-turn OMP adapter through Stratum's Docker oracle."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evals.factorial_cases import TASKS
from evals.factorial_grader import grade

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.stratum/omp-glm-direct-product-pilot-v4'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-glm-direct-product-pilot-v4-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-omp-glm-direct-product-pilot-v4-results.json'
IDS = ['py-clamp-control', 'py-invoice', 'py-config-merge', 'py-window-decoy',
       'py-cursor', 'py-retry-policy']


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    tasks = [next(t for t in TASKS if t['id'] == name) for name in IDS]
    protocol = {'schema': 4, 'kind': 'stratum_codingrun_omp_direct_development_with_independent_review',
                'model': 'zai/glm-5.3-flash', 'omp_version': '18.2.9', 'ids': IDS,
                'adapter_sha256': sha(ROOT / 'stratum/omp_adapter.py'),
                'task_hashes': {t['id']: hashlib.sha256(json.dumps({k: t[k] for k in ('objective', 'files', 'writable', 'smoke')}, sort_keys=True).encode()).hexdigest() for t in tasks},
                'verifier': 'Parent-owned Docker oracle with authored smoke cases. Heldout grader remains outside model/verifier.',
                'limits': {'max_rounds': 2, 'budget': 5000, 'timeout': 145, 'oracle_timeout': 60},
                'status': 'Development; prior direct patch pilot influenced design.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != protocol:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, protocol)
    rows = json.loads(REPORT.read_text())['rows'] if REPORT.exists() else []
    done = {r['task'] for r in rows}
    for task in tasks:
        if task['id'] in done:
            continue
        workspace = BASE / task['id']
        source = workspace / 'task'
        source.mkdir(parents=True, exist_ok=True)
        for name, body in task['files'].items():
            (source / name).write_text(body)
        catalog = workspace / 'catalog.json'
        catalog.write_text(json.dumps({'module': 'api', 'function': 'run',
                                       'cases': [{'args': [c['input']], 'kwargs': {}, 'expected': c['expected']}
                                                 for c in task['smoke'] if 'expected' in c]}))
        spec = workspace / 'spec.json'
        spec.write_text(json.dumps({'objective': task['objective'], 'writable': task['writable'],
                                    'adapter': [sys.executable, '-I', str(ROOT / 'stratum/omp_adapter.py'), '--review'],
                                    'budget': 5000, 'max_rounds': 2, 'timeout': 145,
                                    'deadline': 360, 'failure_context': True}))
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
        usage = [r.get('usage') or {} for r in state.get('rounds', [])]
        event_files = sorted((workspace / 'coding-runs').rglob('omp-events-*.jsonl'))
        event_usage = []
        for event_file in event_files:
            for line in event_file.read_text().splitlines():
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get('type') == 'message_end' and event.get('message', {}).get('role') == 'assistant':
                    event_usage.append(event['message'].get('usage') or {})
        row = {'task': task['id'], 'status': state.get('status'), 'verified_outcome': state.get('verified_outcome'),
               'success': state.get('status') == 'verified_candidate' and verdict['passed'],
               'heldout': verdict['outcomes'], 'rounds': len(state.get('rounds', [])),
               'usage': usage, 'raw_event_usage': event_usage,
               'total_tokens': sum(u.get('totalTokens', 0) for u in event_usage),
               'elapsed_seconds': elapsed, 'exit_code': p.returncode,
               'raw_events': [str(q.relative_to(ROOT)) for q in event_files],
               'stdout': str((workspace / 'stdout.json').relative_to(ROOT)),
               'stderr': str((workspace / 'stderr.txt').relative_to(ROOT))}
        rows.append(row)
        save(REPORT, {'protocol': str(PROTOCOL.relative_to(ROOT)), 'rows': rows})
        print(json.dumps({'task': task['id'], 'success': row['success'], 'status': row['status'],
                          'tokens': row['total_tokens'], 'rounds': row['rounds'], 'elapsed': elapsed}), flush=True)


if __name__ == '__main__':
    main()
