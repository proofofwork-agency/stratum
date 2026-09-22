"""Deterministic edit-wire ablation; no model reasoning or billed-token claims."""
import argparse
import difflib
import json
from pathlib import Path
import tempfile

from stratum.coding import PROTOCOL, UNIFIED_PROTOCOL, prepare_edits
from stratum.core import Meter, digest, dump
from stratum.patches import lf_lines


def fixtures():
    yield 'small-control.py', 'def add(a, b):\n    return a - b\n', 'def add(a, b):\n    return a + b\n'
    for count in (10, 40, 120):
        before = 'def first(a,b):\n    return a-b\n' + '\n'.join(f'# stable specification detail {i}' for i in range(count)) + '\ndef last(a,b):\n    return a-b\n'
        yield f'distant-{count}.py', before, before.replace('return a-b','return a+b')
    yield 'repeated.py', 'def a():\n    return 0\ndef b():\n    return 0\n', 'def a():\n    return 0\ndef b():\n    return 1\n'
    yield 'format.ts', 'export const plus = (a: number, b: number) => a - b;\nexport const minus = (a: number, b: number) => a + b;\n', 'export const plus = (a: number, b: number) => a + b;\nexport const minus = (a: number, b: number) => a - b;\n'
    yield 'crlf.py', 'def a():\r\n    return 1\r\n', 'def a():\r\n    return 2\r\n'
    yield 'eof.py', 'answer = 1', 'answer = 2'
    yield 'new.py', None, 'answer = 42\n'


def substring(before, after):
    if before is None:
        return '', after
    lo = 0
    while lo < min(len(before),len(after)) and before[lo]==after[lo]:
        lo += 1
    suffix = 0
    while suffix < min(len(before),len(after))-lo and before[-suffix-1]==after[-suffix-1]:
        suffix += 1
    hi, end = len(before)-suffix, len(after)-suffix
    # Preserve common prefix/suffix instead of making the baseline replace the
    # whole file. Widen only to give the current contract a unique exact anchor.
    while not before[lo:hi] or before.count(before[lo:hi]) != 1:
        if hi < len(before):
            hi, end = hi+1, end+1
        elif lo:
            lo -= 1
        else:
            raise ValueError('No existing substring anchor')
    return before[lo:hi], after[lo:end]


def unified(before, after):
    lines = list(difflib.unified_diff(lf_lines(before or ''),lf_lines(after),n=1))[2:]
    return ''.join(line if line.endswith('\n') else line+'\n\\ No newline at end of file\n' for line in lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new report; preserve previous results')
    meter, cases = Meter('cl100k_base'), []
    for name, before, after in fixtures():
        version = digest(before) if before is not None else None
        find, replace = substring(before,after)
        edits = {'substring':{'path':name,'version':version,'find':find,'replace':replace},
                 'unified':{'path':name,'version':version,'diff':unified(before,after)}}
        rows = []
        for kind, edit in edits.items():
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                if before is not None:
                    (root/name).write_bytes(before.encode())
                evidence = [{'path':name,'version':version,'lines':[1,len(lf_lines(before))]}] if before else []
                prepared = prepare_edits(root,[edit],[name],edit_format=kind,evidence=evidence)
                response = {'action':'edit','edits':[edit]}
                protocol = PROTOCOL if kind=='substring' else UNIFIED_PROTOCOL
                rows.append({'format':kind,'correct':prepared[0][1]==after.encode(),
                             'response_units':meter.value(response),'protocol_units':meter.value(protocol),
                             'response':response})
        cases.append({'case':name,'before':before,'after':after,'arms':rows})
    report = {'suite':'strict_edit_protocol_offline','meter':meter.name,'remote_model_calls':0,'cases':cases,
              'all_correct':all(r['correct'] for c in cases for r in c['arms']),
              'totals':{kind:{key:sum(c['arms'][i][key] for c in cases) for key in ['response_units','protocol_units']}
                        for i,kind in enumerate(('substring','unified'))},
              'limitations':['Authored development fixtures, not independent coding tasks.',
                             'Known target patches: no live patch-generation accuracy or repair-round comparison.',
                             'Measures response JSON and protocol only, not full input, line-number display, provider framing or billing.',
                             'Substring baseline preserves common prefix/suffix and widens for uniqueness; not a proof of optimal encoding.',
                             'One diff context line; more context changes size. All failures are retained.']}
    here = Path(__file__).resolve().parents[1]
    report['source_hashes'] = {p:digest((here/p).read_bytes()) for p in ['stratum/patches.py','stratum/coding.py','evals/edit_protocol.py']}
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(dump({k:report[k] for k in ['all_correct','totals','limitations']}))
    raise SystemExit(0 if report['all_correct'] else 1)


if __name__ == '__main__':
    main()
