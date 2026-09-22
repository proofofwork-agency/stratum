"""Controlled synthetic coding experiment, not a native Pi/OMP comparison.

Writes a frozen protocol before inference. Each arm uses the same model adapter,
edit protocol, verifier, round limits and isolated workspace. The baseline sends
all source text plus previous turns; Stratum sends freshly compiled evidence.
No paid/provider request unless --execute is supplied. Reuse the same output
directory to inspect terminal runs without automatically replaying uncertain calls.
"""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
import time

from stratum.coding import CodingRun, manifest, permissions
from stratum.compiler import Compiler
from stratum.core import Meter, StratumError, digest, dump
from stratum.store import Store
from stratum.workflow import command, junit


TASKS = [
    {'id':'batch-boundaries', 'file':'batching.py',
     'objective':'Fix batches(items, size): preserve order, include the final partial batch, return [] for empty items, and raise ValueError for nonpositive size, even with empty items.',
     'source': 'def batches(items, size):\n    return [items[i:i+size] for i in range(0, len(items) - size, size)]\n',
     'visible': "from batching import batches\nassert batches([1,2,3,4,5], 2) == [[1,2],[3,4],[5]]\nassert batches([], 3) == []\n",
     'heldout': "from batching import batches\nfor n in range(12):\n    for size in range(1,8):\n        xs=list(range(n)); groups=batches(xs,size)\n        assert [x for group in groups for x in group] == xs\n        assert all(0 < len(group) <= size for group in groups)\n        assert all(len(group) == size for group in groups[:-1])\nfor size in [0,-1,-100]:\n    for xs in [[],[1,2]]:\n        try: batches(xs,size)\n        except ValueError: pass\n        else: raise AssertionError('nonpositive size accepted')\n"},
    {'id':'header-values', 'file':'headers.py',
     'objective':'Fix parse_headers(lines): split each header on its FIRST colon, trim names and values, lowercase names, preserve duplicate values in arrival order as lists, ignore blank lines, and raise ValueError for missing colon or an empty name.',
     'source': "def parse_headers(lines):\n    out = {}\n    for line in lines:\n        name, value = line.split(':')\n        out[name] = value\n    return out\n",
     'visible': "from headers import parse_headers\nassert parse_headers([' X-ID : a ', 'x-id: b']) == {'x-id':['a','b']}\nassert parse_headers(['Location: https://a:b', '  ']) == {'location':['https://a:b']}\n",
     'heldout': "from headers import parse_headers\nassert parse_headers([]) == {}\nassert parse_headers(['A:', 'a: :v:', '\\t', ' B : z ']) == {'a':['',':v:'],'b':['z']}\nfor line in ['bad', ':value', '  : x']:\n    try: parse_headers([line])\n    except ValueError: pass\n    else: raise AssertionError('invalid header accepted')\n"},
    {'id':'cache-accounting', 'file':'usage.py',
     'objective':'Fix uncached_input(usage): input_tokens includes cached_input_tokens, so subtract cached tokens exactly once. Missing cached_input_tokens means zero. Both counts must be nonnegative integers (booleans are invalid), cached must not exceed input, and invalid data raises ValueError. Require input_tokens.',
     'source': "def uncached_input(usage):\n    return usage.get('input_tokens', 0) + usage.get('cached_input_tokens', 0)\n",
     'visible': "from usage import uncached_input\nassert uncached_input({'input_tokens':100,'cached_input_tokens':40}) == 60\nassert uncached_input({'input_tokens':7}) == 7\n",
     'heldout': "from usage import uncached_input\nfor total in range(20):\n    for cached in range(total+1):\n        assert uncached_input({'input_tokens':total,'cached_input_tokens':cached}) == total-cached\nfor data in [{}, {'input_tokens':True}, {'input_tokens':-1}, {'input_tokens':1.5}, {'input_tokens':2,'cached_input_tokens':3}, {'input_tokens':2,'cached_input_tokens':False}, {'input_tokens':2,'cached_input_tokens':-1}]:\n    try: uncached_input(data)\n    except ValueError: pass\n    else: raise AssertionError('invalid counts accepted: '+repr(data))\n"},
]


def verifier(assertions):
    # Each nonempty assertion program is one executed testcase. The hidden cases
    # include parameter sweeps but are conservatively reported as one testcase.
    return "import sys, traceback, xml.etree.ElementTree as ET\nsuite=ET.Element('testsuite')\ncase=ET.SubElement(suite,'testcase',name='acceptance')\nfailed=False\ntry:\n    exec(" + repr(assertions) + ", {})\nexcept Exception:\n    failed=True\n    ET.SubElement(case,'failure').text=traceback.format_exc()\n    print(traceback.format_exc())\nET.ElementTree(suite).write(sys.argv[1])\nsys.exit(int(failed))\n"


class FullReplayCompiler(Compiler):
    """Explicit full-workspace/transcript baseline; not an oracle-file baseline."""
    def __init__(self, store, meter, directory):
        super().__init__(store, meter)
        self.directory = directory
        self.history = []

    def research(self, *args, **kwargs):
        packet = super().research(*args, **kwargs)
        request = packet['request']
        scope = args[1][0]
        root = Path(self.store.db.execute('SELECT root FROM scopes WHERE name=?', (scope,)).fetchone()[0])
        request['evidence'] = [{'path':name, 'version':version, 'text':(root/name).read_text()}
                               for name, version in manifest(root).items()]
        iteration = kwargs['state']['iteration']
        if iteration > 1:
            previous = json.loads((self.directory / f'response-{iteration-1}.json').read_text())
            answer = json.loads(previous['stdout'])
            answer.pop('usage', None)
            self.history.append({'role':'assistant','content':answer})
        request['history'] = list(self.history)
        units = self.meter.value(request)
        if units > args[2]:
            raise StratumError('Full-transcript baseline exceeded the same input budget')
        # Store only this user turn, not recursively embedded history.
        self.history.append({'role':'user','content':{k:v for k,v in request.items() if k != 'history'}})
        packet.update(request=request, request_hash=digest(dump(request)))
        packet['stats']['units'] = units
        return packet


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='.stratum/live-coding-v2')
    parser.add_argument('--model', default='gpt-6-astra')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    noise = '\n'.join(f'Archive {i}: shipping ledger reference Z{i:04d}; display theme indigo; retention window {i+30} days. Historical training note; unrelated to current utility behavior.' for i in range(180))
    here = Path(__file__).resolve().parent.parent
    source_hashes = {str(p.relative_to(here)): digest(p.read_bytes()) for p in [*sorted((here/'stratum').glob('*.py')),Path(__file__).resolve()]}
    protocol = {'version':2,'suite':'synthetic-development-not-independent-benchmark', 'tasks':TASKS,
                'model':args.model,'reasoning_effort':'medium','cli_version':subprocess.check_output(['codex','--version'],text=True).strip(),
                'python':platform.python_version(),'source_hashes':source_hashes,'background_hash':digest(noise),
                'arms':['full_workspace_replay','stratum_compiled'],'max_rounds':3,'budget_cl100k_base':16000,
                'hidden_checks':'Not sent to model or visible verifier; evaluated only after candidate completion.',
                'acceptance':'Candidate passes visible verifier AND held-out assertions; original remains unchanged.',
                'cost':'CLI input/cached/output tokens; includes CLI overhead; not dollars or known raw provider call count.',
                'ordering':'Baseline first on even task index, compiled first on odd task index. No reruns to select winners.'}
    frozen = output / 'protocol.json'
    if frozen.exists():
        if json.loads(frozen.read_text()) != protocol:
            raise StratumError('Frozen protocol changed; use a new output directory')
    else:
        frozen.write_text(json.dumps(protocol, indent=2))
        for relative in source_hashes:
            artifact = output / 'implementation' / relative
            artifact.parent.mkdir(parents=True, exist_ok=True)
            artifact.write_bytes((here/relative).read_bytes())
    if not args.execute:
        print(dump({'status':'prepared_only','protocol':str(frozen),'provider_calls':0}))
        return
    rows = []
    started = time.monotonic()
    for index, task in enumerate(TASKS):
        arms = protocol['arms'] if index % 2 == 0 else list(reversed(protocol['arms']))
        for arm in arms:
            run_id = task['id']+'-'+arm
            source = output / run_id / 'source'
            if not source.exists():
                source.mkdir(parents=True)
                (source/task['file']).write_text(task['source'])
                (source/'verify.py').write_text(verifier(task['visible']))
                (source/'archive.txt').write_text(noise)
            spec = {'objective':task['objective'],'writable':[task['file']],
                    'adapter':[sys.executable,'-m','stratum.codex_adapter','--model',args.model,'--timeout','180'],
                    'verifier':[sys.executable,'verify.py','{report}'],'budget':16000,'max_rounds':3,'timeout':200,'deadline':650,
                    'requirements':['Preserve public function signature. Implement every specified edge case. Edit only the approved file.']}
            store = Store(output / run_id / 'state.sqlite')
            try:
                directory = store.path.parent / 'coding-runs' / digest(run_id)
                compiler = FullReplayCompiler(store, Meter('cl100k_base'), directory) if arm == 'full_workspace_replay' else Compiler(store, Meter('cl100k_base'))
                result = CodingRun(compiler).run(spec, source, run_id)
                hidden_passed = False
                hidden = None
                if result['status'] in {'verified_candidate','already_passes'}:
                    candidate = Path(result['candidate'])
                    report = output / run_id / 'hidden.xml'
                    # -c preserves candidate cwd in sys.path; hidden source is not in candidate.
                    hidden = command([sys.executable,'-B','-c',verifier(task['heldout']),str(report)], candidate, 10,
                                     env={'PATH':str(Path(sys.executable).parent), 'PYTHONDONTWRITEBYTECODE':'1'})
                    hidden_passed = (hidden['exit_code'] == 0 and junit(report)['failures'] == 0
                                     and manifest(candidate) == result['verified_manifest']
                                     and permissions(candidate, result['verified_manifest']) == result['verified_permissions'])
                usages = [r.get('usage') for r in result['rounds']]
                known = all(u and u.get('source') == 'codex_cli_reported' for u in usages)
                usage_totals = {key:sum(u['raw'].get(key,0) for u in usages) for key in ['input_tokens','cached_input_tokens','output_tokens']} if known else None
                row = {'task':task['id'],'arm':arm,'status':result['status'],'success':result['verified_outcome'] and hidden_passed,
                       'hidden_passed':hidden_passed,'original_unchanged':manifest(source)==result['baseline'],
                       'adapter_invocations':len(result['rounds']),'owned_input_units':result['input_units'],
                       'cli_usage':usage_totals,'usage_complete':known,'billed_cost_usd':None,'candidate':result['candidate'],
                       'error':result.get('error'),'raw_rounds':result['rounds']}
                (output/run_id/'result.json').write_text(json.dumps({'summary':row,'run':result,'heldout':hidden},indent=2))
                rows.append(row)
                report_data = {'protocol_hash':digest(frozen.read_bytes()),'elapsed_seconds':round(time.monotonic()-started,2),'runs':rows}
                (output/'results.json').write_text(json.dumps(report_data,indent=2))
                print(dump(row),flush=True)
            finally:
                store.close()


if __name__ == '__main__':
    main()
