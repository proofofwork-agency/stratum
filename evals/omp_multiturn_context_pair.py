"""Development study of OMP multi-turn context and Stratum evidence elision."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.stratum/omp-multiturn-context'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-multiturn-context-protocol.json'
REPORT = ROOT / 'docs/audits/2026-09-23-omp-multiturn-context-results.json'
DB = ROOT / '.stratum/omp-glm-prefetch-validation-pair/evidence.sqlite'
SYSTEM = 'Answer from source evidence using an available search tool. Keep the final answer short. Do not modify files.'
TASKS = [
    {'id': 'event-sink', 'prompt': 'In pi/packages/agent/src/agent-loop.ts, what exported type names the AgentEvent callback? Reply with the name only.', 'must': ['AgentEventSink']},
    {'id': 'grep-timeout', 'prompt': 'In oh-my-pi/packages/coding-agent/src/tools/grep.ts, what exact integer literal is assigned to SEARCH_GREP_TIMEOUT_MS? Reply with the literal only.', 'must': ['30_000']},
    {'id': 'witness-grade', 'prompt': 'In stratum/witness.py, what exact grade string identifies a matching source excerpt? Reply with the string only.', 'must': ['current_source_excerpt']},
    {'id': 'raw-limit', 'prompt': 'In oh-my-pi/packages/coding-agent/src/tools/read.ts, which constant is assigned to MAX_ARTIFACT_RAW_INLINE_BYTES? Reply with the constant name only.', 'must': ['DEFAULT_MAX_BYTES']},
    {'id': 'image-estimate', 'prompt': 'In pi/packages/coding-agent/src/core/compaction/compaction.ts, what integer literal is assigned to ESTIMATED_IMAGE_CHARS? Reply with the literal only.', 'must': ['4800']},
    {'id': 'recall-first', 'prompt': 'What exact type name did you report in the first turn? Reply with the name only.', 'must': ['AgentEventSink']},
    {'id': 'bun-lock', 'prompt': 'In stratum/store.py, which Bun lockfile name appears in LOCKS? Reply with the filename only.', 'must': ['bun.lock']},
    {'id': 'recall-pair', 'prompt': 'Give the two exact answers you gave for the grep timeout and source-excerpt grade, separated by a comma.', 'must': ['30_000', 'current_source_excerpt']},
]
ARMS = ['baseline', 'prefetch', 'prefetch_elide']
ORDER = [(i, arm) for i in range(len(TASKS)) for arm in (ARMS[i % 3:] + ARMS[:i % 3])]


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n')


def prepare():
    definition = {'schema': 1, 'kind': 'omp_multiturn_context_development',
                  'model': 'zai/glm-5.3-flash', 'thinking': 'low', 'omp_version': '18.2.9',
                  'system_prompt': SYSTEM, 'tasks': TASKS, 'arms': ARMS, 'order': ORDER,
                  'plugin_sha256': hashlib.sha256((ROOT / 'integrations/omp-prefetch.ts').read_bytes()).hexdigest(),
                  'core_sha256': {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in ['integrations/bridge.mjs', 'stratum/locate.py', 'stratum/cli.py']},
                  'db': str(DB), 'cache': 'Provider cache uncontrolled; report cache read/write separately',
                  'grading': 'Exact required strings in final assistant text, all attempts retained',
                  'primary': 'Quality and all-attempt total model tokens across eight turns. Compare prefetch and prefetch_elide to isolate context elision.'}
    if PROTOCOL.exists() and json.loads(PROTOCOL.read_text()) != definition:
        raise RuntimeError('Frozen protocol changed')
    save(PROTOCOL, definition)
    if not DB.exists():
        raise RuntimeError('Source-only index is missing')
    for arm in ARMS:
        (BASE / arm).mkdir(parents=True, exist_ok=True)


def run(i, arm):
    task = TASKS[i]
    env = os.environ.copy()
    env.update(STRATUM_DB=str(DB), STRATUM_SCOPES='stratum,pi,omp', STRATUM_MAX_BUDGET='4000',
               STRATUM_METER='utf8_bytes', STRATUM_SEMANTIC='0',
               STRATUM_PYTHON=str(ROOT / '.venv/bin/python'),
               STRATUM_PREFETCH_PREFIXES='{"oh-my-pi":"omp"}',
               STRATUM_CONTEXT_ELIDE='1' if arm == 'prefetch_elide' else '0')
    cmd = ['omp', '--no-extensions', '--no-skills', '--no-rules', '--no-title',
           '--session-dir', str(BASE / arm), '--system-prompt', SYSTEM,
           '--model', 'zai/glm-5.3-flash', '--thinking', 'low', '--mode', 'json',
           '--max-time', '2m', '-p', task['prompt']]
    if i:
        cmd.append('--continue')
    if arm == 'baseline':
        cmd += ['--tools', 'read,grep']
    else:
        cmd += ['--tools', 'read,grep,stratum_research,stratum_expand,stratum_locate',
                '-e', str(ROOT / 'integrations/omp-prefetch.ts')]
    start = time.monotonic()
    p = subprocess.run(cmd, cwd=ROOT.parent, env=env, capture_output=True, text=True, timeout=145)
    elapsed = round(time.monotonic() - start, 3)
    raw = BASE / arm / f'{i+1:02d}-{task["id"]}.jsonl'
    raw.write_text(p.stdout)
    events = []
    for line in p.stdout.splitlines():
        try: events.append(json.loads(line))
        except json.JSONDecodeError: pass
    messages = [e['message'] for e in events if e.get('type') == 'message_end' and e.get('message', {}).get('role') == 'assistant']
    answer = '\n'.join(c.get('text', '') for m in messages for c in m.get('content', []) if c.get('type') == 'text')
    tools = [e.get('toolName') for e in events if e.get('type') == 'tool_execution_start']
    usage = {k: sum((m.get('usage') or {}).get(k, 0) for m in messages) for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}
    usage['estimated_cost_usd'] = sum(((m.get('usage') or {}).get('cost') or {}).get('total', 0) for m in messages)
    valid = bool(messages) and all(m.get('provider') == 'zai' and m.get('model') == 'glm-5.3-flash' for m in messages)
    sessions = [e.get('id') for e in events if e.get('type') == 'session']
    return {'turn': i+1, 'task': task['id'], 'arm': arm, 'session_id': sessions[0] if sessions else None,
            'valid_model': valid, 'success': valid and messages[-1].get('stopReason') == 'stop' and all(s in answer for s in task['must']),
            'answer': answer, 'tools': tools, 'provider_turns': len(messages), 'usage': usage,
            'elapsed_seconds': elapsed, 'exit_code': p.returncode,
            'raw': str(raw.relative_to(ROOT)), 'stderr_tail': p.stderr[-500:]}


def main():
    prepare()
    receipt = json.loads(REPORT.read_text()) if REPORT.exists() else {'rows': []}
    done = {(r['turn']-1, r['arm']) for r in receipt['rows']}
    for i, arm in ORDER:
        if (i, arm) in done: continue
        print(json.dumps({'start': i+1, 'arm': arm}), flush=True)
        row = run(i, arm)
        receipt['rows'].append(row)
        receipt['protocol'] = str(PROTOCOL.relative_to(ROOT))
        save(REPORT, receipt)
        print(json.dumps({'end': i+1, 'arm': arm, 'success': row['success'],
                          'tokens': row['usage']['totalTokens'], 'tools': row['tools'],
                          'elapsed': row['elapsed_seconds']}), flush=True)


if __name__ == '__main__':
    main()
