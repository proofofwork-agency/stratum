"""True in-process OMP RPC development study of persistent context."""
import dataclasses
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / 'oh-my-pi/python/omp-rpc/src'))
from omp_rpc import RpcClient  # noqa: E402

from evals.omp_multiturn_context_pair import TASKS, ARMS, ORDER, SYSTEM  # noqa: E402

BASE = ROOT / '.stratum/omp-multiturn-rpc'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-multiturn-rpc-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-omp-multiturn-rpc-results.json'
DB = ROOT / '.stratum/omp-glm-prefetch-validation-pair/evidence.sqlite'


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def main():
    definition = {'schema': 1, 'kind': 'omp_multiturn_rpc_context_development',
                  'model': 'zai/glm-5.3-flash', 'thinking': 'low', 'omp_version': '18.2.9',
                  'system_prompt': SYSTEM, 'tasks': TASKS, 'arms': ARMS, 'order': ORDER,
                  'plugin_sha256': hashlib.sha256((ROOT / 'integrations/omp-prefetch.ts').read_bytes()).hexdigest(),
                  'core_sha256': {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in ['integrations/bridge.mjs', 'stratum/locate.py', 'stratum/cli.py']},
                  'client': 'oh-my-pi/python/omp-rpc/src RpcClient, three persistent processes; no session save',
                  'cache': 'Provider cache uncontrolled; report cache reads/writes separately',
                  'grading': 'Exact required strings in final assistant text, all turns retained',
                  'primary': 'Quality and all-attempt total model tokens across eight turns; prefetch versus prefetch_elide isolates context elision.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != definition:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, definition)
    BASE.mkdir(parents=True, exist_ok=True)
    receipt = {'protocol': str(PROTOCOL.relative_to(ROOT)), 'rows': []}
    with ExitStack() as stack:
        clients = {}
        for arm in ARMS:
            env = os.environ.copy()
            env.update(STRATUM_DB=str(DB), STRATUM_SCOPES='stratum,pi,omp', STRATUM_MAX_BUDGET='4000',
                       STRATUM_METER='utf8_bytes', STRATUM_SEMANTIC='0',
                       STRATUM_PYTHON=str(ROOT / '.venv/bin/python'),
                       STRATUM_PREFETCH_PREFIXES='{"oh-my-pi":"omp"}',
                       STRATUM_CONTEXT_ELIDE='1' if arm == 'prefetch_elide' else '0')
            extra = ['--no-extensions', '--system-prompt', SYSTEM]
            if arm != 'baseline':
                extra += ['-e', str(ROOT / 'integrations/omp-prefetch.ts')]
            tools = ('read', 'grep') if arm == 'baseline' else ('read', 'grep', 'stratum_research', 'stratum_expand', 'stratum_locate')
            clients[arm] = stack.enter_context(RpcClient(
                model='zai/glm-5.3-flash', thinking='low', no_session=True, no_skills=True,
                no_rules=True, no_title=True, tools=tools, extra_args=extra,
                env=env, cwd=ROOT.parent, request_timeout=145))
        for i, arm in ORDER:
            print(json.dumps({'start': i+1, 'arm': arm}), flush=True)
            started = time.monotonic()
            turn = clients[arm].prompt_and_wait(TASKS[i]['prompt'], timeout=145)
            elapsed = round(time.monotonic() - started, 3)
            events = [dataclasses.asdict(e) for e in turn.events]
            raw = BASE / f'{arm}-{i+1:02d}-{TASKS[i]["id"]}.json'
            save(raw, events)
            messages = [e.message for e in turn.events if e.type == 'message_end' and e.message.get('role') == 'assistant']
            usage = {k: sum((m.get('usage') or {}).get(k, 0) for m in messages) for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}
            usage['estimated_cost_usd'] = sum(((m.get('usage') or {}).get('cost') or {}).get('total', 0) for m in messages)
            history = clients[arm].get_messages()
            first_user_present = any(m.get('role') == 'user' and any(c.get('type') == 'text' and TASKS[0]['prompt'] in c.get('text', '') for c in m.get('content', [])) for m in history)
            answer = turn.assistant_text or ''
            valid = bool(messages) and all(m.get('provider') == 'zai' and m.get('model') == 'glm-5.3-flash' for m in messages)
            row = {'turn': i+1, 'task': TASKS[i]['id'], 'arm': arm, 'valid_model': valid,
                   'history_count': len(history), 'first_user_present': first_user_present,
                   'success': valid and first_user_present and all(s in answer for s in TASKS[i]['must']),
                   'answer': answer, 'usage': usage, 'provider_turns': len(messages),
                   'tool_calls': [e.tool_name for e in turn.events if e.type == 'tool_execution_start'],
                   'elapsed_seconds': elapsed, 'raw': str(raw.relative_to(ROOT))}
            receipt['rows'].append(row)
            save(REPORT, receipt)
            print(json.dumps({'end': i+1, 'arm': arm, 'success': row['success'],
                              'tokens': usage['totalTokens'], 'history': len(history),
                              'tools': row['tool_calls'], 'elapsed': elapsed}), flush=True)


if __name__ == '__main__':
    main()
