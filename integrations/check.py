"""Run the local suite and emit a measured report, not a hard-coded test count."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import sys
import time
import unittest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    paths = sorted([*root.joinpath('stratum').rglob('*.py'), *root.joinpath('tests').rglob('test_*.py'), Path(__file__).resolve()])
    def hashes():
        return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    before = hashes()
    started = time.monotonic()
    suite = unittest.defaultTestLoader.discover(str(root/'tests'))
    result = unittest.TextTestRunner(stream=sys.stderr).run(suite)
    unchanged = before == hashes()
    report = {'suite':'local_unittest', 'recorded_at':datetime.now(timezone.utc).isoformat(),
              'python':platform.python_version(), 'tests_run':result.testsRun,
              'failures':len(result.failures), 'errors':len(result.errors), 'skipped':len(result.skipped),
              'expected_failures':len(result.expectedFailures), 'unexpected_successes':len(result.unexpectedSuccesses),
              'source_unchanged':unchanged, 'passed':result.wasSuccessful() and result.testsRun>0 and unchanged,
              'elapsed_seconds':round(time.monotonic()-started,3), 'source_hashes':before,
              'boundary':'Local tests only; not live provider, native integration or production-isolation certification.'}
    rendered = json.dumps(report, indent=2)+'\n'
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end='')
    raise SystemExit(0 if report['passed'] else 1)


if __name__ == '__main__':
    main()
