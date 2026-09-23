"""Development pilot: one bounded model turn proposes complete replacement files."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evals.factorial_cases import TASKS
from evals.factorial_grader import grade

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.stratum/omp-glm-direct-patch-pilot'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-glm-direct-patch-pilot-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-omp-glm-direct-patch-pilot-results.json'
IDS = ['py-clamp-control', 'py-invoice', 'py-config-merge', 'py-window-decoy',
       'py-cursor', 'py-retry-policy', 'ts-headers', 'ts-route-match']
SYSTEM = ('You are a source patch generator. Do not use tools. Return one JSON object only: '
          '{"files":{"relative_file_name":"complete replacement source"}}. '
          'Include every file that must change and no unchanged files. Keep exports and run(x).')


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def response_text(events):
    messages = [e['message'] for e in events if e.get('type') == 'message_end'
                and e.get('message', {}).get('role') == 'assistant']
    return '\n'.join(c.get('text', '') for m in messages for c in m.get('content', []) if c.get('type') == 'text'), messages


def main():
    tasks = [next(t for t in TASKS if t['id'] == name) for name in IDS]
    protocol = {'schema': 1, 'kind': 'glm_direct_full_file_patch_development',
                'model': 'zai/glm-5.3-flash', 'thinking': 'low', 'omp_version': '18.2.9',
                'ids': IDS, 'system': SYSTEM, 'task_hashes': {
                    t['id']: hashlib.sha256(json.dumps({k: t[k] for k in ('objective', 'files', 'writable')}, sort_keys=True).encode()).hexdigest()
                    for t in tasks},
                'prompt': 'Objective and all original task files in JSON. No tool calls. Return complete replacements.',
                'grading': 'Parent-owned heldout cases, exact writable path check; no verifier feedback to model.',
                'status': 'Development pilot, not paired randomised validation.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != protocol:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, protocol)
    rows = json.loads(REPORT.read_text())['rows'] if REPORT.exists() else []
    done = {r['task'] for r in rows}
    for task in tasks:
        if task['id'] in done:
            continue
        workspace = BASE / task['id']
        workspace.mkdir(parents=True, exist_ok=True)
        candidate = workspace / 'task'
        candidate.mkdir(exist_ok=True)
        for name, body in task['files'].items():
            (candidate / name).write_text(body)
        prompt = json.dumps({'objective': task['objective'], 'files': task['files']}, separators=(',', ':'))
        cmd = ['omp', '--no-extensions', '--no-skills', '--no-rules', '--no-title', '--no-session',
               '--no-tools', '--system-prompt', SYSTEM, '--model', 'zai/glm-5.3-flash',
               '--thinking', 'low', '--mode', 'json', '--max-time', '2m', '-p', prompt]
        started = time.monotonic()
        p = subprocess.run(cmd, cwd=workspace, capture_output=True, text=True, timeout=130)
        elapsed = round(time.monotonic() - started, 3)
        (workspace / 'events.jsonl').write_text(p.stdout)
        events = []
        for line in p.stdout.splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        answer, messages = response_text(events)
        match = re.search(r'\{[\s\S]*\}', answer)
        proposed, parse_error = None, ''
        try:
            proposed = json.loads(match.group(0)) if match else None
            if not isinstance(proposed, dict) or not isinstance(proposed.get('files'), dict):
                raise ValueError('No files object')
            if not set(proposed['files']).issubset(task['writable']):
                raise ValueError('Outside writable paths')
            for name, content in proposed['files'].items():
                if not isinstance(content, str):
                    raise ValueError('Non-string source')
                (candidate / name).write_text(content)
        except (ValueError, TypeError, AttributeError) as exc:
            parse_error = str(exc)
        verdict = grade(task, candidate, 'heldout')
        usage = {k: sum((m.get('usage') or {}).get(k, 0) for m in messages)
                 for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}
        row = {'task': task['id'], 'success': bool(messages) and p.returncode == 0 and not parse_error and verdict['passed'],
               'heldout': verdict['outcomes'], 'parse_error': parse_error,
               'changed': sorted(proposed['files']) if isinstance(proposed, dict) and isinstance(proposed.get('files'), dict) else [],
               'usage': usage, 'elapsed_seconds': elapsed, 'provider_turns': len(messages),
               'exit_code': p.returncode, 'raw': str((workspace / 'events.jsonl').relative_to(ROOT))}
        rows.append(row)
        save(REPORT, {'protocol': str(PROTOCOL.relative_to(ROOT)), 'rows': rows})
        print(json.dumps({'task': task['id'], 'success': row['success'], 'tokens': usage['totalTokens'],
                          'elapsed': elapsed, 'parse_error': parse_error}), flush=True)


if __name__ == '__main__':
    main()
