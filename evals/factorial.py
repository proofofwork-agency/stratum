"""Frozen four-arm coding experiment. No inference without explicit --execute.

User-selected transport: local OpenCode codex-delegator on a ChatGPT plan.
The transport is identical in all arms, but is NOT the direct HTTP adapter.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from stratum.coding import CodingRun, manifest, permissions
from stratum.compiler import Compiler
from stratum.core import Meter, StratumError, digest, dump
from stratum.store import Store
from stratum.workflow import command
from evals.factorial_cases import TASKS
from evals.factorial_grader import grade

ROOT = Path(__file__).resolve().parents[1]
ARMS = [('substring', False), ('unified', False), ('substring', True), ('unified', True)]
# Balanced Latin square: each arm occupies each position three times; ordered
# predecessor pairs are balanced. Frozen, no ordering selected after outcomes.
ORDER = [[0, 1, 3, 2], [1, 2, 0, 3], [2, 3, 1, 0], [3, 0, 2, 1]]


def arm_name(arm):
    return arm[0] + ('-locations' if arm[1] else '-plain')


def hashes():
    paths = [*sorted((ROOT/'stratum').glob('*.py')),
             *(ROOT/'evals'/n for n in ['factorial.py', 'factorial_cases.py', 'factorial_grader.py', 'delegate_adapter.ts', 'delegate_events.ts'])]
    delegate = ROOT.parent.parent/'opencode/packages/codex-delegator'
    return {str(p): digest(p.read_bytes()) for p in [*paths, *sorted((delegate/'src').glob('*.ts')), delegate/'package.json']}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')


def freeze(output, model):
    output.mkdir(parents=True, exist_ok=True)
    body = {'version': 1, 'tasks': TASKS, 'model': model, 'reasoning_effort': 'medium',
            'transport': 'codex-delegator app-server / ChatGPT plan / fresh thread per call',
            'arms': [arm_name(a) for a in ARMS], 'order': ORDER,
            'budget_bytes': 16000, 'max_rounds': 3, 'max_adapter_invocations': 144,
            'timeout_seconds': 180, 'task_deadline_seconds': 600,
            'source_hashes': hashes(),
            'acceptance': 'Observed smoke pass AND all parent-owned heldout assertions pass AND original and tested candidate bytes/modes unchanged.',
            'abstention': 'Explicit abstain action; counted as an unsuccessful task, not dropped.',
            'quality_gate': 'Zero paired success losses versus substring-plain, including short controls. No equivalence or population claim from N=12.',
            'primary': 'All-attempt reported input + output divided by verified successful tasks; also paired task totals, success, calls and end-to-end latency.',
            'default_gate': 'Complete 48-run study, complete usage, no transport/tool contamination, zero paired success losses, at least 10% lower all-attempt tokens per success. Candidate default only, human-readable review before any change.',
            'cache': 'No cache-flush/control in this transport. Stratify receipts as zero observed hits / observed hits / unknown; mixed tasks remain mixed. Fresh thread is NOT proof of cold provider cache.',
            'failure_policy': 'Every failed/ambiguous run retained. No retry or task revision under this freeze. Interrupted started runs require reconciliation.',
            'limits': ['Authored compact fixtures, not independently selected real-repo benchmark',
                       'Misleading legacy-code fixtures are not guaranteed to mislead first retrieval; first evidence is recorded',
                       'Node type stripping executes TypeScript but does not type-check it',
                       'Tests hidden from prompts, not OS-inaccessible to same-user code',
                       'Subscription usage is not marginal dollar billing; internal provider requests and exact model snapshot unknown',
                       'All arms fresh-compile; no additional compaction/autoclear factor',
                       'No native Pi comparison; no 50% or 80% general efficiency claim']}
    path = output/'protocol.json'
    if path.exists():
        previous = json.loads(path.read_text())
        if previous['definition'] != body or previous['definition_hash'] != digest(dump(body)):
            raise StratumError('Frozen task set, runtime or transport changed; do not reuse this experiment')
        if json.loads((output/'catalog.json').read_text()) != {'tasks': TASKS}:
            raise StratumError('Frozen grader catalog changed')
        return previous
    result = {'frozen_at': datetime.now(timezone.utc).isoformat(), 'definition_hash': digest(dump(body)), 'definition': body}
    write_json(path, result)
    write_json(output/'catalog.json', {'tasks': TASKS})
    return result


def materialize(root, files):
    root.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        path = root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def preflight(output):
    """Check fixtures without model inference. No fixture tuning after live runs."""
    rows = []
    with tempfile.TemporaryDirectory(prefix='stratum-factorial-check-') as tmp:
        for task in TASKS:
            root = Path(tmp)/task['id']
            materialize(root, task['files'])
            baseline = grade(task, root, 'smoke')
            materialize(root, task['reference'])
            smoke, hidden = grade(task, root, 'smoke'), grade(task, root, 'heldout')
            row = {'task': task['id'], 'baseline_fails': not baseline['passed'],
                   'reference_smoke_passes': smoke['passed'], 'reference_hidden_passes': hidden['passed']}
            rows.append(row)
            if not all(v for k, v in row.items() if k != 'task'):
                write_json(output/'preflight-failure.json', {'row': row, 'smoke': smoke, 'hidden': hidden})
                raise StratumError('Fixture preflight failed: ' + task['id'])
    result = {'provider_calls': 0, 'tasks': rows, 'passed': True}
    write_json(output/'preflight.json', result)
    return result


def usage_from_logs(directory, rounds):
    receipts = []
    for attempt in rounds:
        usage = attempt.get('usage')
        if not usage:
            response = directory/f"response-{attempt['iteration']}.json"
            if response.exists():
                raw = json.loads(response.read_text())
                for line in raw.get('stderr', '').splitlines():
                    try:
                        usage = json.loads(line).get('receipt') or usage
                    except (ValueError, AttributeError):
                        pass
        receipts.append(usage)
    return receipts


def summarize_usage(receipts):
    def total(key):
        values = [r.get(key) if isinstance(r, dict) else None for r in receipts]
        return sum(values) if all(type(v) is int and v >= 0 for v in values) else None
    result = {k: total(k) for k in ['input_tokens', 'output_tokens', 'cached_input_tokens']}
    i, o = result['input_tokens'], result['output_tokens']
    result['total_tokens'] = i + o if i is not None and o is not None else None
    groups = [('unknown' if not isinstance(r, dict) or type(r.get('cached_input_tokens')) is not int else
               'observed_hits' if r['cached_input_tokens'] > 0 else 'observed_zero_hits') for r in receipts]
    result['cache_receipt_groups'] = dict(Counter(groups))
    result['cache_condition'] = groups[0] if groups and len(set(groups)) == 1 else 'mixed' if groups else 'no_calls'
    result['billed_cost_usd'] = None
    return result


def summary(rows):
    arms = {}
    for arm in map(arm_name, ARMS):
        selected = [r for r in rows if r['arm'] == arm]
        complete = all(r['usage']['total_tokens'] is not None for r in selected)
        total = sum(r['usage']['total_tokens'] for r in selected) if complete else None
        successes = sum(r['success'] for r in selected)
        arms[arm] = {'attempted_tasks': len(selected), 'successes': successes,
                     'abstentions': sum(r['status'] == 'abstained' for r in selected),
                     'calls': sum(r['calls'] for r in selected), 'total_tokens': total,
                     'tokens_per_success': total / successes if total is not None and successes else None,
                     'elapsed_seconds': round(sum(r['elapsed_seconds'] for r in selected), 3)}
    control = {r['task']: r for r in rows if r['arm'] == 'substring-plain'}
    for name, stats in arms.items():
        selected = [r for r in rows if r['arm'] == name and r['task'] in control]
        stats['paired_success_losses'] = [r['task'] for r in selected if control[r['task']]['success'] and not r['success']]
    return {'complete': len(rows) == len(TASKS)*4, 'arms': arms,
            'default_changed': False, 'cache_controlled': False, 'billed_cost_usd': None}


def execute(output, protocol):
    definition = protocol['definition']
    probe = command([shutil.which('bun') or 'bun', str(ROOT/'evals/delegate_adapter.ts'), '--probe'], ROOT, 30)
    write_json(output/'transport-probe.json', probe)
    info = json.loads(probe['stdout'])
    if probe['exit_code'] or info.get('authMethod') != 'chatgpt' or info.get('transport') != 'app-server':
        raise StratumError('Subscription app-server unavailable; do not silently mix transports')
    rows = []
    for index, task in enumerate(TASKS):
        for position, arm_index in enumerate(ORDER[index % 4]):
            arm = ARMS[arm_index]
            name = arm_name(arm)
            run_id = task['id'] + '-' + name
            directory = output/run_id
            result_path = directory/'result.json'
            if result_path.exists():
                rows.append(json.loads(result_path.read_text())['summary'])
                continue
            if directory.exists():
                raise StratumError('Unfinished run needs reconciliation; no replay: ' + run_id)
            if hashes() != definition['source_hashes']:
                raise StratumError('Implementation changed during experiment')
            if json.loads((output/'catalog.json').read_text()) != {'tasks': TASKS}:
                raise StratumError('Frozen grader catalog changed')
            directory.mkdir()
            write_json(directory/'started.json', {'run': run_id, 'protocol_hash': protocol['definition_hash']})
            print(dump({'phase': 'task_start', 'run': run_id, 'position': position + 1}), flush=True)
            started = time.monotonic()
            source = directory/'source'
            materialize(source, task['files'])
            spec = {'objective': task['objective'], 'writable': task['writable'],
                    'requirements': ['Preserve run(x) and module APIs. Satisfy all described edge cases. No new dependencies.'],
                    'adapter': [shutil.which('bun') or 'bun', str(ROOT/'evals/delegate_adapter.ts'), '--model', definition['model']],
                    'verifier': [sys.executable, str(ROOT/'evals/factorial_grader.py'), str(output/'catalog.json'), task['id'], '{report}'],
                    'budget': definition['budget_bytes'], 'max_rounds': definition['max_rounds'],
                    'timeout': definition['timeout_seconds'], 'deadline': definition['task_deadline_seconds'],
                    'edit_format': arm[0], 'failure_context': arm[1]}
            store = Store(directory/'state.sqlite')
            try:
                result = CodingRun(Compiler(store, Meter())).run(spec, source, run_id)
                candidate = Path(result['candidate'])
                hidden = grade(task, candidate, 'heldout') if result['verified_outcome'] else None
                intact = (manifest(source) == result['baseline'] and permissions(source, result['baseline']) == result['baseline_permissions'])
                checked = bool(hidden and manifest(candidate) == result['verified_manifest'] and
                               permissions(candidate, result['verified_manifest']) == result['verified_permissions'])
                raw_dir = candidate.parent
                receipts = usage_from_logs(raw_dir, result['rounds'])
                usage = summarize_usage(receipts)
                requests = [json.loads(p.read_text()) for p in sorted(raw_dir.glob('request-*.json'))]
                # The external catalog/reference files are never indexed. Record
                # evidence paths so that retrieval assumptions remain auditable.
                row = {'task': task['id'], 'language': task['language'], 'tags': task['tags'],
                       'arm': name, 'order_position': position + 1, 'status': result['status'],
                       'success': bool(result['verified_outcome'] and hidden and hidden['passed'] and intact and checked),
                       'calls': len(result['rounds']), 'owned_input_bytes': result['input_units'], 'usage': usage,
                       'elapsed_seconds': round(time.monotonic()-started, 3), 'original_unchanged': intact,
                       'error': result.get('error'), 'usage_receipts': receipts,
                       'first_evidence_paths': [e.get('path') for e in requests[0]['evidence']] if requests else [],
                       'location_hints': sum(len(r.get('source_locations', [])) for r in result['receipts'])}
                write_json(result_path, {'summary': row, 'run': result, 'heldout': hidden})
                rows.append(row)
                write_json(output/'results.json', {'protocol_hash': protocol['definition_hash'], 'summary': summary(rows), 'runs': rows})
                print(dump({'phase': 'task_end', **{k: row[k] for k in ['task', 'arm', 'status', 'success', 'calls', 'elapsed_seconds']}, 'usage': usage}), flush=True)
                # Unknown consumed usage / rate limits need deliberate operator
                # reconciliation, not 47 more calls through a failing transport.
                if any(r is None for r in receipts):
                    raise StratumError('Missing usage receipt; experiment stopped with failed run retained')
            finally:
                store.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    output = args.output.resolve()
    protocol = freeze(output, args.model)
    if not (output/'preflight.json').exists():
        preflight(output)
    if args.execute:
        execute(output, protocol)
    else:
        print(dump({'status': 'frozen_prepared_only', 'tasks': len(TASKS), 'runs': len(TASKS)*4,
                    'provider_calls': 0, 'protocol_hash': protocol['definition_hash']}))


if __name__ == '__main__':
    main()
