"""Run the source suite and installed wheel smoke for one macOS Python."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
WHEEL = ROOT / '.stratum/guarded-wheel-v13c/stratum_context_runtime-0.1.0-py3-none-any.whl'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('tag', choices=('311', '312', '314'))
    parser.add_argument('python')
    args = parser.parse_args()
    python = Path(args.python).absolute()
    if not python.is_file():
        parser.error('Python executable does not exist')
    prefix = ROOT / 'docs/audits' / f'2026-09-23-guarded-v13c-suite-macos-py{args.tag}.json'
    wheel_out = ROOT / 'docs/audits' / f'2026-09-23-guarded-wheel-v13c-macos-py{args.tag}.json'
    wheel_hash = hashlib.sha256(WHEEL.read_bytes()).hexdigest()
    run = subprocess.run([str(python), '-m', 'unittest', 'discover', '-s', 'tests', '-q'],
                         cwd=ROOT, capture_output=True, text=True, timeout=180)
    combined = run.stdout + run.stderr
    count = re.search(r'Ran (\d+) tests? in ([0-9.]+)s', combined)
    skip = re.search(r'skipped=(\d+)', combined)
    result = {'schema': 1, 'platform': 'macos', 'python': str(python),
              'wheel_sha256': wheel_hash, 'tests': int(count.group(1)) if count else None,
              'seconds': float(count.group(2)) if count else None,
              'skipped': int(skip.group(1)) if skip else 0, 'exit_code': run.returncode,
              'passed': run.returncode == 0 and count is not None and int(count.group(1)) == 199 and not skip,
              'output_tail': combined[-2500:]}
    prefix.write_text(json.dumps(result, indent=2) + '\n')
    if result['passed']:
        smoke = subprocess.run([str(python), 'evals/wheel_smoke.py', '--wheel', str(WHEEL),
                                '--output', str(wheel_out)], cwd=ROOT,
                               capture_output=True, text=True, timeout=180)
        result['wheel_smoke_exit_code'] = smoke.returncode
        result['wheel_smoke_output_tail'] = (smoke.stdout + smoke.stderr)[-1000:]
        prefix.write_text(json.dumps(result, indent=2) + '\n')
    else:
        smoke = None
    wheel = json.loads(wheel_out.read_text()) if wheel_out.exists() else {'passed': False}
    print(json.dumps({'platform': 'macos', 'python': args.tag, 'tests': result['tests'],
                      'suite_passed': result['passed'], 'wheel_passed': wheel.get('passed')}))
    if not result['passed'] or smoke is None or smoke.returncode or not wheel.get('passed'):
        sys.exit(1)


if __name__ == '__main__':
    main()
