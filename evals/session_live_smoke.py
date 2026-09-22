"""Opt-in live cross-file state smoke test; not a competitive comparison.

Freeze inputs before inference. A fresh output directory and explicit --execute
are required, so uncertain calls are never automatically replayed.
"""
import argparse
import json
from pathlib import Path
import sys

from stratum.compiler import Compiler
from stratum.core import Meter, digest, dump
from stratum.session import Session
from stratum.store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--without-witnesses', action='store_true')
    parser.add_argument('--compact-ids', action='store_true')
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        parser.error('Choose a fresh output directory; do not replay uncertain calls')
    output.mkdir(parents=True)
    root = output/'sources'
    root.mkdir()
    sources = {'record_00.txt':'STATUS: AMBER_731\nNEXT: ledger_17.txt\n',
               'ledger_17.txt':'STATUS: VIOLET_284\nNEXT: END\n'}
    for name, content in sources.items():
        (root/name).write_text(content)
    expected = {'record_00.txt':'AMBER_731', 'ledger_17.txt':'VIOLET_284'}
    spec = {'objective':'Read record_00.txt STATUS. Follow NEXT links until END. Return every visited filename and STATUS as a JSON map encoded in the answer string. Cite every source.',
            'scopes':['chain'],'adapter':[sys.executable,'-m','stratum.codex_adapter','--timeout','90'],
            'budget':3500,'total_input_budget':10500,'max_calls':3,'timeout':100,'deadline':300}
    if args.compact_ids:
        spec['adapter'].append('--compact-ids')
    here = Path(__file__).resolve().parents[1]
    protocol = {'suite':'live_cross_file_state_smoke','spec':spec,'expected':expected,
                'decision_witnesses':not args.without_witnesses,
                'compact_ids':args.compact_ids,
                'source_hashes':{p:digest((here/p).read_bytes()) for p in ['stratum/session.py','stratum/compiler.py','stratum/witness.py','stratum/compact.py','stratum/codex_adapter.py','evals/session_live_smoke.py']},
                'corpus_hashes':{p:digest(v) for p,v in sources.items()},
                'model':'existing CLI default, not explicitly pinned','reasoning_effort':'medium',
                'limitations':['One synthetic live smoke task, not a matched performance benchmark.',
                               'CLI-reported usage includes transport instructions; provider billing remains unknown.',
                               'Current source evidence is the only permitted model input; tool use fails the adapter.']}
    (output/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n')
    if not args.execute:
        print(dump({'status':'protocol_frozen_no_model_call','path':str(output)}))
        return
    store = Store(output/'state.sqlite')
    try:
        store.index('chain', root)
        result = Session(Compiler(store, Meter('cl100k_base'), decision_evidence=not args.without_witnesses)).run(spec, root, 'live-state-smoke')
        try:
            answer_correct = json.loads(result.get('answer','null')) == expected
        except ValueError:
            answer_correct = False
        refs = result.get('citations', [])
        paths = {store.expand(ref)['uri'] for ref in refs}
        actions = [a.get('action') for a in result['attempts']]
        unchanged = all((root/name).read_text()==content for name,content in sources.items())
        report = {**protocol,'result':result,'answer_correct':answer_correct,'all_sources_cited':paths==set(sources),
                  'sources_unchanged':unchanged,'actions':actions,'used_advance':'advance' in actions}
        report['passed'] = answer_correct and report['all_sources_cited'] and unchanged and result['status']=='answered_unverified'
        (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(dump({k:report[k] for k in ['passed','answer_correct','all_sources_cited','sources_unchanged','actions','used_advance']}))
        if not report['passed']:
            raise SystemExit('Live smoke failed; receipts retained, no automatic replay')
    finally:
        store.close()


if __name__ == '__main__':
    main()
