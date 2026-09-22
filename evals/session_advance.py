"""Protocol ablation: separate remember/research versus atomic advance.

Both arms use the current engine, scoped citation carry-forward and the same
scripted adapter. Only action granularity and advertised protocol differ. This
isolates orchestration overhead, not live model competence or billed tokens.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import random
import sys
import tempfile
from unittest.mock import patch

from stratum.compiler import Compiler
from stratum.core import Meter, digest, dump
from stratum.session import Session, RESPONSE
from stratum.store import Store


ADAPTER = r'''
import json,re,sys
p=json.load(sys.stdin)
assert len(p['evidence']) == 1, 'Expected one relevant source, not oracle context'
e=p['evidence'][0]
name=e['path']
value=re.search(r'^STATUS: (\w+)$',e['text'],re.M).group(1)
next_path=re.search(r'^NEXT: (\S+)$',e['text'],re.M).group(1)
observation={'name':name,'value':value,'citations':[e['ref']]}
remembered={d['name']:d for d in p['decisions']}
if next_path != 'END':
    query='Read '+next_path+' STATUS NEXT'
    if 'advance' in p['response']['actions']:
        out={'action':'advance','query':query,'observations':[observation]}
    elif name not in remembered:
        out={'action':'remember',**observation}
    else:
        out={'action':'research','query':query}
else:
    values={k:d['value'] for k,d in remembered.items()}
    values[name]=value
    refs=list(dict.fromkeys([r for d in remembered.values() for r in d['refs']]+[e['ref']]))
    out={'action':'answer','answer':json.dumps(values,sort_keys=True),'citations':refs}
print(json.dumps(out))
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='evals/session-advance-v1.json')
    parser.add_argument('--decision-evidence', action='store_true')
    args = parser.parse_args()
    output = Path(args.output)
    if output.exists():
        parser.error('Choose a new output path; retain previous evidence')
    legacy = deepcopy(RESPONSE)
    del legacy['actions']['advance']
    legacy['rules'] = ('Do not repeat an unchanged search. Record a useful cross-turn decision before changing focus. '
                       'Recorded decisions are claims, not verified truth. Use abstain when evidence is insufficient.')
    runs = []
    randomizer = random.Random(20260921)
    with tempfile.TemporaryDirectory(prefix='stratum-advance-') as tmp:
        for length in (1, 2, 3, 6, 10):
            root = Path(tmp)/f'chain-{length}'
            root.mkdir()
            expected, corpus = {}, {}
            for index in range(length):
                name = f'record_{index:02}.txt'
                expected[name] = f'VALUE_{randomizer.randrange(1_000_000):06}'
                next_path = f'record_{index+1:02}.txt' if index+1 < length else 'END'
                content = f'STATUS: {expected[name]}\nNEXT: {next_path}\n'
                (root/name).write_text(content)
                corpus[name] = digest(content)
            for arm, response in [('separate', legacy), ('advance', RESPONSE)]:
                store = Store(Path(tmp)/f'{length}-{arm}.sqlite')
                try:
                    store.index('chain', root)
                    session = Session(Compiler(store, Meter('cl100k_base'), decision_evidence=args.decision_evidence))
                    spec = {'objective':'Read record_00.txt STATUS. Follow NEXT links and report every record status as a JSON map.',
                            'scopes':['chain'],'adapter':[sys.executable,'-c',ADAPTER],
                            'max_calls':30,'budget':3500,'total_input_budget':100000}
                    with patch('stratum.session.RESPONSE', response):
                        result = session.run(spec, root, f'{length}-{arm}')
                    answer = json.loads(result['answer']) if result.get('answer') else None
                    packets, output_bytes = [], 0
                    for row in store.db.execute("SELECT s.uri,b.text FROM sources s JOIN blobs b ON b.hash=s.hash WHERE s.scope='session-audit' ORDER BY s.uri"):
                        value = json.loads(row['text'])
                        if row['uri'].endswith('/request'):
                            packets.append({'request_hash':value['request_hash'],'input_units':value['stats']['units'],
                                            'decisions':len(value['request']['decisions']),
                                            'evidence_paths':[e['path'] for e in value['request']['evidence']]})
                        else:
                            output_bytes += len(value['stdout'].encode())
                    correct = answer == expected and len(set(result.get('citations', []))) == length
                    runs.append({'arm':arm,'chain_length':length,'corpus_hashes':corpus,'expected':expected,
                                 'correct':correct,'status':result['status'],'error':result.get('error'),
                                 'adapter_invocations':result['adapter_invocations'],'owned_input_units':result['input_units'],
                                 'output_bytes':output_bytes,'packets':packets})
                    print(dump({k:v for k,v in runs[-1].items() if k not in {'corpus_hashes','packets','expected'}}), flush=True)
                finally:
                    store.close()
    totals = {arm:{'calls':sum(r['adapter_invocations'] for r in runs if r['arm']==arm),
                   'owned_input_units':sum(r['owned_input_units'] for r in runs if r['arm']==arm),
                   'output_bytes':sum(r['output_bytes'] for r in runs if r['arm']==arm)} for arm in ('separate','advance')}
    root = Path(__file__).resolve().parents[1]
    report = {'suite':'scripted_cross_file_protocol_ablation','meter':'cl100k_base','remote_model_calls':0,
              'decision_evidence':args.decision_evidence,
              'all_correct':all(r['correct'] for r in runs),'totals':totals,'runs':runs,
              'source_hashes':{p:digest((root/p).read_bytes()) for p in ['stratum/session.py','stratum/compiler.py','stratum/witness.py','stratum/store.py','evals/session_advance.py']},
              'limitations':['Scripted action selection; not live model reasoning, correctness or billed tokens.',
                             'Both arms use current freshness/scoping and citation carry-forward; not a frozen old-engine comparison.',
                             'Includes one-step control to expose additional protocol overhead where advance is unused.',
                             'Synthetic linked records are not representative coding tasks or independent held-out validation.']}
    output.write_text(json.dumps(report,indent=2)+'\n')
    if not report['all_correct']:
        raise SystemExit('Protocol outcome gate failed; failures retained')
    print(dump(totals))


if __name__ == '__main__':
    main()
