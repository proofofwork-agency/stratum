"""JSON-only OMP transport for Stratum's verified coding runner.

The adapter receives a compiler packet on stdin and returns a source edit
proposal. It never writes candidate files; CodingRun owns applying and testing.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


SYSTEM = (
    'You are a source patch generator. Do not use tools. Return one JSON object '
    'only: {"files":{"relative_file_name":"complete replacement source"}}. '
    'Include every file that must change and no unchanged files. Preserve public APIs.'
)


def complete_sources(packet: dict) -> dict[str, str]:
    """Use only evidence that reconstructs an entire versioned source file."""
    versions = packet.get('state', {}).get('current_versions', {})
    sources = {}
    for item in packet.get('evidence', []):
        name = item.get('path')
        if name not in versions or not isinstance(versions[name], str):
            continue
        if item.get('lines', [None])[0] != 1 or item.get('version') != versions[name]:
            continue
        text = item.get('text', '')
        if item.get('text_format') == 'numbered_lines':
            parsed = []
            for expected, line in enumerate(text.splitlines(), 1):
                match = re.fullmatch(r'(\d+): (.*)', line)
                if not match or int(match[1]) != expected:
                    break
                parsed.append(match[2])
            else:
                text = '\n'.join(parsed)
        if item.get('line_endings', 'LF') == 'LF':
            for body in (text + '\n', text):
                if sha256(body.encode()).hexdigest() == versions[name]:
                    sources[name] = body
                    break
    return sources


def parse_omp_events(raw: str, provider: str, model: str) -> tuple[dict, dict]:
    events = []
    for line in raw.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if any(e.get('type') == 'tool_execution_start' for e in events):
        raise ValueError('OMP attempted a tool call during restricted inference')
    messages = [e['message'] for e in events if e.get('type') == 'message_end'
                and e.get('message', {}).get('role') == 'assistant']
    if not messages or any(m.get('provider') != provider or m.get('model') != model for m in messages):
        raise ValueError('OMP did not return a response from the selected model')
    message = messages[-1]
    if message.get('stopReason') != 'stop':
        raise ValueError('OMP model response did not finish')
    answer = ''.join(item.get('text', '') for item in message.get('content', []) if item.get('type') == 'text')
    match = re.search(r'\{[\s\S]*\}', answer)
    if not match:
        raise ValueError('OMP did not return a JSON object')
    proposal = json.loads(match.group(0))
    if not isinstance(proposal, dict):
        raise ValueError('OMP proposal must be an object')
    files = proposal.get('files') if 'files' in proposal else proposal
    if not isinstance(files, dict):
        raise ValueError('OMP proposal must contain source files')
    return files, {k: sum((m.get('usage') or {}).get(k, 0) for m in messages)
                   for k in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')}


def infer(packet: dict, *, executable: str = 'omp', model_id: str = 'zai/glm-5.3-flash',
          timeout: int = 120, review: bool = False, transport: str = 'sdk') -> dict:
    state = packet.get('state', {})
    writable = state.get('writable')
    versions = state.get('current_versions')
    if not isinstance(writable, list) or not isinstance(versions, dict) or not all(isinstance(x, str) for x in writable):
        raise ValueError('Invalid coding packet')
    sources = complete_sources(packet)
    missing = [name for name in writable if versions.get(name) is not None and name not in sources]
    if missing:
        return {'action': 'research', 'edits': [], 'query': 'Complete current source for ' + ', '.join(missing),
                'reason': 'The supplied evidence does not reconstruct the versioned files'}
    prompt = json.dumps({'objective': packet.get('objective'), 'requirements': packet.get('requirements', []),
                         'files': sources, 'last_verification': state.get('last_verification')},
                        ensure_ascii=False, separators=(',', ':'))
    provider, _, exact_model = model_id.partition('/')
    if not exact_model:
        raise ValueError('Model must be provider/model')
    if transport == 'sdk':
        cmd = ['bun', str(Path(__file__).with_name('omp_direct.mjs'))]
    elif transport == 'cli':
        cmd = [executable, '--no-extensions', '--no-skills', '--no-rules', '--no-title', '--no-session',
               '--no-tools', '--system-prompt', SYSTEM, '--model', model_id, '--thinking', 'low',
               '--mode', 'json', '--max-time', f'{timeout}s', '-p', prompt]
    else:
        raise ValueError('Unknown OMP transport')
    iteration = state.get('iteration')
    def call_omp(command: list[str], phase: str, task_prompt: str) -> tuple[dict, dict]:
        with tempfile.TemporaryDirectory(prefix='stratum-omp-adapter-') as folder:
            input_text = json.dumps({'model': model_id, 'system': SYSTEM, 'prompt': task_prompt}) if transport == 'sdk' else None
            run = subprocess.run(command, input=input_text, cwd=Path(folder),
                                 capture_output=True, text=True, timeout=timeout + 10)
        # Preserve even malformed responses in CodingRun's private audit
        # directory, outside the candidate, for all-attempt accounting.
        if isinstance(iteration, int) and 1 <= iteration <= 10:
            Path(f'omp-events-{iteration}-{phase}.jsonl').write_text(run.stdout)
        if run.returncode:
            raise ValueError('OMP inference failed: ' + run.stderr[-500:])
        return parse_omp_events(run.stdout, provider, exact_model)

    proposed, usage = call_omp(cmd, 'draft', prompt)
    if not set(proposed).issubset(set(writable)) or not all(isinstance(v, str) for v in proposed.values()):
        raise ValueError('OMP proposed an invalid or nonwritable file')
    if review and proposed:
        candidate = {**sources, **proposed}
        review_prompt = json.dumps({'objective': packet.get('objective'),
                                    'requirements': packet.get('requirements', []),
                                    'original_files': sources, 'proposed_files': candidate,
                                    'instruction': 'Review against every stated edge case. Return a files object containing only corrected full replacement files. Return an empty files object if the proposed files are correct.'},
                                   ensure_ascii=False, separators=(',', ':'))
        review_cmd = cmd if transport == 'sdk' else [*cmd[:-2], '-p', review_prompt]
        corrected, review_usage = call_omp(review_cmd, 'review', review_prompt)
        if not set(corrected).issubset(set(writable)) or not all(isinstance(v, str) for v in corrected.values()):
            raise ValueError('OMP review proposed an invalid or nonwritable file')
        proposed = {**proposed, **corrected}
        usage = {k: usage.get(k, 0) + review_usage.get(k, 0) for k in usage}
    edits = [{'path': name, 'version': versions[name], 'find': sources.get(name, ''), 'replace': body}
             for name, body in proposed.items() if body != sources.get(name, '')]
    if not edits:
        return {'action': 'abstain', 'edits': [], 'reason': 'OMP proposed no changes', 'usage': usage}
    return {'action': 'edit', 'edits': edits, 'reason': 'Complete source replacements', 'usage': usage}


def main(argv=None):
    parser = argparse.ArgumentParser(description='OMP one-turn adapter for Stratum CodingRun')
    parser.add_argument('--model', default='zai/glm-5.3-flash')
    parser.add_argument('--executable', default='omp')
    parser.add_argument('--timeout', type=int, default=120)
    parser.add_argument('--review', action='store_true', help='Request a second independent edge-case review before returning edits')
    parser.add_argument('--transport', choices=['sdk', 'cli'], default='sdk')
    args = parser.parse_args(argv)
    try:
        print(json.dumps(infer(json.load(sys.stdin), executable=args.executable,
                               model_id=args.model, timeout=args.timeout, review=args.review,
                               transport=args.transport)))
    except (ValueError, OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
