"""Isolated OpenCode Sol pair with explicit workspace directory."""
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
from stratum.locate import bundle
from stratum.store import Store

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.stratum/opencode-sol-coding-pair-v2'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-opencode-sol-coding-pair-v2-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-opencode-sol-coding-pair-v2-results.json'
IDS = ['py-cursor', 'py-retry-policy']
SELECTED = [next(t for t in TASKS if t['id'] == name) for name in IDS]
ORDER = [(t['id'], a) for t, arms in zip(SELECTED, [('off', 'on'), ('on', 'off')]) for a in arms]


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare():
    definition = {'schema': 2, 'kind': 'opencode_codex_delegate_sol_coding_pair_development_explicit_dir',
                  'model': 'codex-delegate/gpt-6-sol', 'variant': 'low',
                  'opencode_version': '1.18.16+local.941e71d',
                  'tasks': [{k: t[k] for k in ('id', 'language', 'objective', 'files', 'writable')} for t in SELECTED],
                  'order': ORDER,
                  'on': 'Same OpenCode model and tools; prompt includes Stratum fresh bounded entry-plus-local-import source bundle',
                  'off': 'Same OpenCode model and tools; objective prompt only',
                  'working_directory': 'Each invocation passes --dir pointing to its own isolated workspace, to avoid delegate cwd ambiguity',
                  'bundle_sha256': sha(ROOT / 'stratum/locate.py'),
                  'grading': 'Parent-owned heldout cases; exact unchanged-file gate; all attempts retained',
                  'cache': 'Provider cache uncontrolled; OpenCode step_finish total includes cache read',
                  'primary': 'Verified success and all-attempt total tokens, cost and wall time.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != definition:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, definition)
    for task in SELECTED:
        for arm in ('on', 'off'):
            workspace = BASE / task['id'] / arm
            candidate = workspace / 'task'
            candidate.mkdir(parents=True, exist_ok=True)
            for name, body in task['files'].items():
                path = candidate / name
                if not path.exists(): path.write_text(body)
            if arm == 'on':
                store = Store(workspace / 'evidence.sqlite')
                try: store.index('task', candidate)
                finally: store.close()


def prompt(task, arm, workspace):
    objective = f"Fix task/api.py and any needed helper files. Objective: {task['objective']} Preserve run(x). Edit only task/ files. Do not read evaluation files."
    if arm == 'off': return objective
    store = Store(workspace / 'evidence.sqlite')
    try: evidence = bundle(store, 'task', 'api.py', budget=3500)
    finally: store.close()
    snippets = '\n\n'.join(f"{e['path']} SHA-256 {e['version']}:\n{e['text']}" for e in evidence['evidence'])
    return objective + '\n\n<stratum_evidence>\nFresh indexed source bytes for the entry and direct local imports; other files may exist. Use these to plan the edit, and reread if anything is missing or changed.\n' + snippets + '\n</stratum_evidence>'


def run(task, arm):
    workspace = BASE / task['id'] / arm
    candidate = workspace / 'task'
    before = {p.name: sha(p) for p in candidate.iterdir() if p.is_file()}
    cmd = ['opencode', 'run', '--dir', str(workspace), '-m', 'codex-delegate/gpt-6-sol', '--variant', 'low',
           '--format', 'json', prompt(task, arm, workspace)]
    started = time.monotonic()
    p = subprocess.run(cmd, cwd=workspace, capture_output=True, text=True, timeout=300)
    elapsed = round(time.monotonic()-started, 3)
    raw = workspace / 'events.jsonl'
    raw.write_text(p.stdout)
    events = []
    for line in p.stdout.splitlines():
        try: events.append(json.loads(line))
        except json.JSONDecodeError: pass
    steps = [e['part'] for e in events if e.get('type') == 'step_finish']
    texts = [e['part'].get('text', '') for e in events if e.get('type') == 'text']
    total = sum((x.get('tokens') or {}).get('total', 0) for x in steps)
    cache = sum(((x.get('tokens') or {}).get('cache') or {}).get('read', 0) for x in steps)
    after = {p.name: sha(p) for p in candidate.iterdir() if p.is_file()}
    changed = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
    gate = set(changed).issubset(set(task['writable']))
    verdict = grade(task, candidate, 'heldout')
    return {'task': task['id'], 'arm': arm, 'success': p.returncode == 0 and gate and verdict['passed'],
            'heldout_passed': verdict['passed'], 'heldout_outcomes': verdict['outcomes'],
            'write_gate': gate, 'changed': changed, 'answer': '\n'.join(texts),
            'total_tokens': total, 'cache_read_tokens': cache,
            'estimated_cost_usd': sum(x.get('cost', 0) or 0 for x in steps),
            'provider_turns': len(steps), 'elapsed_seconds': elapsed, 'exit_code': p.returncode,
            'raw': str(raw.relative_to(ROOT)), 'stderr_tail': p.stderr[-500:]}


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
                          'tokens': row['total_tokens'], 'turns': row['provider_turns'],
                          'elapsed': row['elapsed_seconds']}), flush=True)


if __name__ == '__main__':
    main()
