"""Opt-in live codec integration smoke: real edit/version checks and JUnit.

One existing arithmetic fixture, not a coding-quality or efficiency benchmark.
The source tree is never promoted or modified; the candidate remains inspectable.
"""
import argparse
import json
from pathlib import Path
import sys

from stratum.accounting import coding_report
from stratum.coding import CodingRun, manifest
from stratum.compiler import Compiler
from stratum.core import Meter, digest, dump
from stratum.store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        parser.error('Use a new directory; no automatic replay of uncertain effects')
    output.mkdir(parents=True)
    project = Path(__file__).resolve().parents[1]
    root = project/'examples/coding-demo'
    before = manifest(root)
    spec = json.loads((project/'examples/coding-demo.json').read_text())
    spec.update(adapter=[sys.executable,'-m','stratum.codex_adapter','--timeout','90','--compact-ids'],
                verifier=[sys.executable,'verify.py','{report}'],timeout=100,deadline=150,max_rounds=1,budget=3500)
    protocol = {'suite':'live_compact_edit_contract_smoke','spec':spec,'baseline':before,
                'source_hashes':{p:digest((project/p).read_bytes()) for p in ['stratum/compact.py','stratum/codex_adapter.py','stratum/coding.py','evals/compact_coding_live.py']},
                'limitations':['One previously used elementary coding fixture, three visible acceptance checks, no held-out checks.',
                               'CLI default model unpinned; no control arm or performance claim.',
                               'Candidate copy and verifiers are not an OS sandbox. No source promotion.']}
    (output/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n')
    if not args.execute:
        print(dump({'status':'protocol_frozen_no_model_call'}))
        return
    store = Store(output/'state.sqlite')
    try:
        result = CodingRun(Compiler(store,Meter('cl100k_base'))).run(spec,root,'compact-code-smoke')
        unchanged = manifest(root)==before
        report = {**protocol,'result':result,'accounting':coding_report(result),'original_unchanged':unchanged,
                  'passed':result.get('verified_outcome') is True and unchanged}
        (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(dump({'status':result['status'],'passed':report['passed'],'original_unchanged':unchanged,'calls':len(result['rounds'])}))
        if not report['passed']:
            raise SystemExit('Live edit smoke failed; receipts retained')
    finally:
        store.close()


if __name__ == '__main__':
    main()
