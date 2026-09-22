"""Local feature ablation: required evidence and noisy failure extraction.

No chat model or provider requests. Synthetic development fixtures, not a
competitor benchmark or evidence of end-to-end model quality/cost superiority.
"""
import argparse
import json
from pathlib import Path
import tempfile

from stratum.compiler import Compiler
from stratum.core import digest, dump, Meter
from stratum.signals import failure_signal
from stratum.store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='evals/local-planning-v1.json')
    args = parser.parse_args()
    meter = Meter('cl100k_base')
    rows, failures = [], []
    with tempfile.TemporaryDirectory(prefix='stratum-planning-eval-') as folder:
        root = Path(folder)
        store = Store(root/'state.sqlite')
        try:
            compiler = Compiler(store, meter)
            for index in range(12):
                repo = root/f'case-{index}'
                package = repo/'pkg'
                package.mkdir(parents=True)
                seed = 'pkg/checkout.py'
                name = f'compute_invoice_case_{index}'
                (repo/seed).write_text(f'from .policy import RATIO\ndef {name}(n):\n    return n * RATIO\n')
                expected = f'RATIO = {index+31}'
                chain = index >= 8
                (package/'policy.py').write_text('from .rules import RATIO\n' if chain else '# background\n'*100+expected+'\n')
                if chain:
                    (package/'rules.py').write_text('# background\n'*100+expected+'\n')
                scope = f'case-{index}'
                store.index(scope, repo)
                for depth in [0,1,2]:
                    packet = compiler.research(name, [scope], 4000, seed_paths=[seed], dependency_depth=depth)
                    present = any(expected in e['text'] for e in packet['request']['evidence'])
                    rows.append({'case':index,'family':'two_hop' if chain else 'one_hop','depth':depth,
                                 'required_definition_present':present,'request_units':packet['stats']['units'],
                                 'budget':4000,'scope_snapshot':packet['snapshot'],'request_hash':packet['request_hash'],
                                 'local_bytes_read':packet['stats']['local_bytes_read'],
                                 'planning':packet['stats'].get('dependency_planning')})
                report = repo/'result.xml'
                marker = f'Boundary mismatch: expected {index+31}, observed 0'
                report.write_text(f'<testsuite><testcase name="boundary_{index}"><failure message="{marker}">assert actual == expected</failure></testcase></testsuite>')
                stdout = marker+'\n'+('Successful cleanup with no useful failure information.\n'*2000)
                old = (stdout+'\n')[-2000:]
                new = failure_signal(report, stdout, '')
                failures.append({'case':index,'tail_has_failure':marker in old,'structured_has_failure':marker in dump(new),
                                 'tail_bytes':len(old.encode()),'structured_bytes':len(dump(new).encode()),
                                 'raw_output_bytes':len(stdout.encode()),'tail_units':meter.count(old),
                                 'structured_units':meter.value(new)})
        finally:
            store.close()
    summary = {}
    for depth in [0,1,2]:
        selected = [r for r in rows if r['depth']==depth]
        summary[str(depth)] = {'definitions_found':sum(r['required_definition_present'] for r in selected),
                              'cases':len(selected),'total_request_units':sum(r['request_units'] for r in selected),
                              'all_within_budget':all(r['request_units']<=r['budget'] for r in selected)}
    source = Path(__file__).resolve().parent.parent
    report = {'suite':'synthetic_local_feature_ablation','chat_model_calls':0,'provider_calls':0,'meter':meter.name,
              'source_hashes':{str(p.relative_to(source)):digest(p.read_bytes()) for p in [*sorted((source/'stratum').glob('*.py')),Path(__file__).resolve()]},
              'summary':summary,'retrieval_cases':rows,'failure_cases':failures,
              'limitations':['Not independent held-out cases or a native harness comparison.',
                             'Definition presence is not semantic correctness or task completion.',
                             'Dependency expansion adds evidence and can increase context size.',
                             'No paid-model savings, latency advantage or dollar claim follows.']}
    Path(args.output).write_text(json.dumps(report,indent=2)+'\n')
    print(dump({'output':args.output,'retrieval':summary,'failure_signal':{
        'tail_preserves':sum(f['tail_has_failure'] for f in failures),
        'structured_preserves':sum(f['structured_has_failure'] for f in failures),
        'tail_total_bytes':sum(f['tail_bytes'] for f in failures),
        'structured_total_bytes':sum(f['structured_bytes'] for f in failures)}}))


if __name__ == '__main__':
    main()
