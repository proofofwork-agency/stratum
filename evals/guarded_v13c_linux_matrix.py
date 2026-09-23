"""Run the current wheel and source suite in a Linux image with host Docker oracle."""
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


def hashes():
    paths = sorted([*ROOT.glob('stratum/**/*.py'), *ROOT.glob('stratum/*.mjs'),
                    *ROOT.glob('integrations/*.mjs'), *ROOT.glob('integrations/*.ts'),
                    *ROOT.glob('tests/*.py')])
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('tag', choices=('311', '312', '314'))
    args = parser.parse_args()
    image = f'stratum-test-linux:py{args.tag}-bun'
    wheel_hash = hashlib.sha256(WHEEL.read_bytes()).hexdigest()
    before = hashes()
    shared = ROOT / '.stratum' / f'guarded-linux-wheel-tmp-{args.tag}'
    shared.mkdir(parents=True, exist_ok=True)
    shared.chmod(0o777)
    suite_out = ROOT / 'docs/audits' / f'2026-09-23-guarded-v13c-suite-linux-py{args.tag}.json'
    wheel_out = ROOT / 'docs/audits' / f'2026-09-23-guarded-wheel-v13c-linux-py{args.tag}.json'
    script = '''import os,subprocess,sys
wheel,output,tmpdir=sys.argv[1:]
install=subprocess.run([sys.executable,'-m','pip','install','--force-reinstall','--no-deps','-q',wheel],capture_output=True,text=True)
if install.returncode: print('INSTALL_FAILED',install.stderr[-1000:]);sys.exit(2)
suite=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-q'],capture_output=True,text=True)
print('SUITE_START')
print((suite.stdout+suite.stderr)[-6000:])
print('SUITE_END')
if suite.returncode:sys.exit(3)
env=os.environ.copy();env['TMPDIR']=tmpdir
smoke=subprocess.run([sys.executable,'evals/wheel_smoke.py','--wheel',wheel,'--output',output],capture_output=True,text=True,env=env)
if smoke.returncode:print('WHEEL_FAILED',smoke.stdout[-1000:],smoke.stderr[-1000:]);sys.exit(4)
'''
    command = ['docker', 'run', '--rm', '--pull=never',
               '--mount', 'type=bind,src=/var/run/docker.sock,dst=/var/run/docker.sock',
               '--mount', f'type=bind,src={ROOT},dst={ROOT}',
               '--workdir', str(ROOT), image, 'python', '-c', script,
               str(WHEEL), str(wheel_out), str(shared)]
    run = subprocess.run(command, capture_output=True, text=True, timeout=240)
    combined = run.stdout + run.stderr
    match = re.search(r'Ran (\d+) tests? in ([0-9.]+)s', combined)
    skipped = re.search(r'skipped=(\d+)', combined)
    suite = {'schema': 1, 'platform': 'linux', 'image': image,
             'wheel_sha256': wheel_hash, 'tests': int(match.group(1)) if match else None,
             'seconds': float(match.group(2)) if match else None,
             'skipped': int(skipped.group(1)) if skipped else 0,
             'exit_code': run.returncode, 'source_unchanged': before == hashes(),
             'passed': run.returncode == 0 and match is not None and int(match.group(1)) == 199
             and not skipped and before == hashes(), 'output_tail': combined[-2500:]}
    suite_out.write_text(json.dumps(suite, indent=2) + '\n')
    wheel = json.loads(wheel_out.read_text()) if wheel_out.exists() else {'passed': False}
    print(json.dumps({'image': image, 'suite_passed': suite['passed'],
                      'tests': suite['tests'], 'skipped': suite['skipped'],
                      'wheel_passed': wheel['passed'], 'exit_code': run.returncode}))
    if not suite['passed'] or not wheel['passed']:
        sys.exit(1)


if __name__ == '__main__':
    main()
