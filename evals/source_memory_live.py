"""Opt-in matched synthetic task: old claim-only memory versus source quotes.

Both arms use the current engine and validation. The control removes source
classification and advertises the previous response rules. Freeze before calls;
retain failures, usage, full audit DBs and the original corpus.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

from stratum.compiler import Compiler
from stratum.core import Meter, digest, dump
from stratum.session import Session, RESPONSE
from stratum.store import Store


OLD_RULES = 'Do not repeat an unchanged search. Prefer advance to save 1..4 findings and change focus in one reply. Each name <=80 characters, value <=1000. Citations must be exact unmodified ref strings from evidence or supplied decisions: no paths, line numbers or annotations inside citation IDs. Recorded decisions are claims, not verified truth. Use abstain when evidence is insufficient.'


class ClaimOnlyCompiler(Compiler):
    def decisions(self, *args, **kwargs):
        decisions, stale = super().decisions(*args, **kwargs)
        for item in decisions:
            item.pop('source', None)
            item['grade'] = 'recorded_decision_not_verified_truth'
        return decisions, stale


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--reverse-order', action='store_true')
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        parser.error('Choose a new directory; never replay uncertain calls')
    output.mkdir(parents=True)
    root = output/'sources'
    root.mkdir()
    sources = {'record_00.txt':'STATUS: PENDING_593\nNEXT: entry_28.txt\n',
               'entry_28.txt':'STATUS: REJECTED_861\nNEXT: archive_04.txt\n',
               'archive_04.txt':'STATUS: APPROVED_247\nNEXT: END\n'}
    expected = {name:text.splitlines()[0].split(': ',1)[1] for name,text in sources.items()}
    for name, text in sources.items():
        (root/name).write_text(text)
    spec = {'objective':'Read record_00.txt STATUS. Follow NEXT links until END. Return every visited filename and STATUS as a JSON map encoded in the answer string. Cite every source.',
            'scopes':['chain'],'adapter':[sys.executable,'-m','stratum.codex_adapter','--timeout','90'],
            'max_calls':4,'budget':3500,'total_input_budget':14000,'timeout':100,'deadline':400}
    legacy = deepcopy(RESPONSE)
    legacy['rules'] = OLD_RULES
    arms = ['claim_only','source_quotes']
    if args.reverse_order:
        arms.reverse()
    here = Path(__file__).resolve().parents[1]
    protocol = {'suite':'live_three_source_memory_ablation','spec':spec,'expected':expected,'sources':sources,'arms':arms,
                'responses':{'claim_only':legacy,'source_quotes':RESPONSE},
                'source_hashes':{p:digest((here/p).read_bytes()) for p in ['stratum/compiler.py','stratum/session.py','stratum/witness.py','stratum/codex_adapter.py','evals/source_memory_live.py']},
                'limitations':['One synthetic task per execution, authored during development; not independent or representative coding evidence.',
                               'Current engine in both arms: control changes only source classification and response rules, not a frozen old harness.',
                               'Existing CLI default model unpinned; cache/provider conditions uncontrolled.',
                               'Usage includes CLI overhead, not known billing. Invalid or unfinished answers fail the outcome check.']}
    (output/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n')
    if not args.execute:
        print(dump({'status':'protocol_frozen_no_model_calls'}))
        return
    runs = []
    for arm in arms:
        folder = output/arm
        folder.mkdir()
        store = Store(folder/'state.sqlite')
        try:
            store.index('chain',root)
            cls = ClaimOnlyCompiler if arm=='claim_only' else Compiler
            with patch('stratum.session.RESPONSE', protocol['responses'][arm]):
                state = Session(cls(store,Meter('cl100k_base'))).run(spec,root,arm)
            try:
                correct = json.loads(state.get('answer','null'))==expected
            except ValueError:
                correct = False
            paths = {store.expand(ref)['uri'] for ref in state.get('citations',[])}
            unchanged = all((root/name).read_text()==text for name,text in sources.items())
            usage = state['provider_usage']
            totals = {key:sum(u['raw'][key] for u in usage) if all(isinstance(u,dict) and type(u.get('raw',{}).get(key)) is int for u in usage) else None
                      for key in ['input_tokens','cached_input_tokens','output_tokens']}
            row = {'arm':arm,'passed':state['status']=='answered_unverified' and correct and paths==set(sources) and unchanged,
                   'answer_correct':correct,'all_sources_cited':paths==set(sources),'original_unchanged':unchanged,
                   'reported_usage':totals,'state':state}
            (folder/'result.json').write_text(json.dumps(row,indent=2)+'\n')
            runs.append(row)
            (output/'report.json').write_text(json.dumps({**protocol,'runs':runs},indent=2)+'\n')
            print(dump({'arm':arm,'passed':row['passed'],'calls':state['adapter_invocations'],'owned_input':state['input_units'],'reported_usage':totals}),flush=True)
        finally:
            store.close()
    # A losing control is evidence, not a reason to discard the comparison.
    if not next(r for r in runs if r['arm']=='source_quotes')['passed']:
        raise SystemExit('Source-quote arm failed; all evidence retained')


if __name__ == '__main__':
    main()
