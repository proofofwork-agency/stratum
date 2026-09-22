"""Offline token/round-trip check on previously captured real harness requests.

No model calls. Fixtures are copied into the report for reproducibility; hashes
in source text and model claims must remain untouched.
"""
import argparse
import json
from pathlib import Path
import sqlite3

from stratum.compact import LocalIds
from stratum.core import Meter, digest, dump


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='evals/compact-ids-v1.json')
    parser.add_argument('--fixtures', help='Replay packets from an earlier report')
    args = parser.parse_args()
    path = Path(args.output)
    if path.exists():
        parser.error('Choose a new output file; retain previous reports')
    if args.fixtures:
        fixtures = [(c['case'],c['original_request']) for c in json.loads(Path(args.fixtures).read_text())['cases']]
    else:
        files = sorted(Path('.stratum/live-coding-v2').glob('*-stratum_compiled/coding-runs/*/request-1.json'))
        if len(files) != 3:
            parser.error('Need the three recorded compiled coding requests, or --fixtures')
        fixtures = [(str(p),json.loads(p.read_text())) for p in files]
        db = Path('.stratum/session-witness-control-v1/state.sqlite')
        if not db.is_file():
            parser.error('Missing recorded session input database; use --fixtures')
        connection = sqlite3.connect(f'file:{db}?mode=ro',uri=True)
        for uri,text in connection.execute("SELECT s.uri,b.text FROM sources s JOIN blobs b ON b.hash=s.hash WHERE s.scope='session-audit' AND s.uri LIKE '%/request' ORDER BY s.uri"):
            fixtures.append((f'session:{uri}',json.loads(text)['request']))
        connection.close()
        fixtures.append(('no-identifiers-control',{'objective':'Return one JSON object saying hello.'}))
    meter = Meter('cl100k_base')
    rows = []
    for name, packet in fixtures:
        before = dump(packet)
        codec = LocalIds(packet)
        # Exercise both typed restoration surfaces without claiming LLM quality.
        canonical = {'citations':list(codec.maps['ref']),
                     'edits':[{'path':p,'version':v,'find':'literal v1 r1','replace':'unchanged payload'}
                              for p,v in packet.get('state',{}).get('current_versions',{}).items()]}
        shortened = {'citations':list(codec.reverse['ref']),
                     'edits':[{'path':p,'version':v,'find':'literal v1 r1','replace':'unchanged payload'}
                              for p,v in codec.packet.get('state',{}).get('current_versions',{}).items()]}
        restored = codec.restore(shortened)
        texts_unchanged = all([e.get('text') for e in packet.get(k,[])]==[e.get('text') for e in codec.packet.get(k,[])]
                              for k in ('evidence','decision_evidence'))
        values_unchanged = [d.get('value') for d in packet.get('decisions',[])]==[d.get('value') for d in codec.packet.get('decisions',[])]
        rows.append({'case':name,'original_request':packet,'original_hash':digest(before),
                     'original_units':meter.value(packet),'compact_units':meter.value(codec.packet),
                     'roundtrip_equal':restored==canonical,'source_and_claim_text_unchanged':texts_unchanged and values_unchanged,
                     'original_unmodified':dump(packet)==before,'transport':codec.stats})
    original = sum(r['original_units'] for r in rows)
    compact = sum(r['compact_units'] for r in rows)
    root = Path(__file__).resolve().parents[1]
    report = {'suite':'request_local_identifier_codec','meter':meter.name,'remote_model_calls':0,'cases':rows,
              'summary':{'original_units':original,'compact_units':compact,'reduction':1-compact/original,
                         'all_roundtrips_equal':all(r['roundtrip_equal'] and r['source_and_claim_text_unchanged'] and r['original_unmodified'] for r in rows)},
              'source_hashes':{p:digest((root/p).read_bytes()) for p in ['stratum/compact.py','evals/compact_ids.py']},
              'limitations':['Captured synthetic coding/session inputs, not an independent corpus.',
                             'Owned serialized request tokens, not provider framing, billing or model quality.',
                             'Only typed identifier fields are encoded; free text remains untouched.',
                             'Do not enable for tasks requiring reasoning about the literal digest values.']}
    path.write_text(json.dumps(report,indent=2)+'\n')
    print(dump(report['summary']))
    if not report['summary']['all_roundtrips_equal']:
        raise SystemExit('Codec preservation gate failed')


if __name__ == '__main__':
    main()
