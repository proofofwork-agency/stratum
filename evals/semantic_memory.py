"""Fresh-process RSS ablation of exact semantic search, with identical vectors.

The reference is the frozen previous Stratum algorithm, not a competitor. A
deterministic 384-dimensional encoder excludes model startup to isolate search.
Absolute process RSS includes Python, NumPy and SQLite; no chat-model calls.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
import tempfile
import time

from stratum.core import digest, dump
from stratum.store import Store


def peak_rss():
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform == 'darwin' else value*1024)


class FixedEncoder:
    def query_embed(self, query):
        return iter([[1.0] + [0.0]*383])


def worker(args):
    from stratum.semantic import HybridRetriever
    from reference_semantic_materialized import MaterializedReference
    store = Store(args.db)
    retriever = (HybridRetriever if args.worker == 'streaming' else MaterializedReference)(
        store, encoder=FixedEncoder(), fingerprint='memory-fixture-v1')
    before = peak_rss()
    start = time.perf_counter()
    results = retriever.search('zzsemanticmeasurement'+args.trial, ['benchmark'], args.limit)
    elapsed = time.perf_counter()-start
    after = peak_rss()
    store.close()
    print(dump({'arm':args.worker,'trial':args.trial,'peak_rss_bytes':after,
                'peak_before_search_bytes':before,'increment_over_prior_peak_bytes':max(0,after-before),
                'seconds':round(elapsed,6),'returned_ids':[r['id'] for r in results],
                'scores':[r.get('semantic_similarity') for r in results],'stats':retriever.stats}))


def prepare(db, chunks):
    import numpy as np
    store = Store(db)
    store.db.execute('CREATE TABLE IF NOT EXISTS embeddings(chunk TEXT, model TEXT, vector BLOB, PRIMARY KEY(chunk,model))')
    rng = np.random.default_rng(20260921)
    with store.db:
        for index in range(chunks):
            store.ingest('benchmark',f'document-{index}.txt',f'Record {index}. '+'ordinary background material; '*125)
            source = store.db.execute("SELECT id FROM sources WHERE scope='benchmark' AND uri=?", (f'document-{index}.txt',)).fetchone()[0]
            cid = store.db.execute('SELECT id FROM chunks WHERE source=?', (source,)).fetchone()[0]
            vector = rng.normal(size=384).astype('<f4')
            cosine = 0.6+0.39*index/max(chunks-1,1)
            vector[1:] *= np.sqrt(1-cosine*cosine)/np.linalg.norm(vector[1:])
            vector[0] = cosine
            store.db.execute('INSERT INTO embeddings VALUES(?,?,?)', (cid,'memory-fixture-v1',vector.tobytes()))
    snapshot = store.snapshot(['benchmark'])
    store.close()
    return snapshot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', choices=['materialized','streaming'])
    parser.add_argument('--db')
    parser.add_argument('--trial', default='0')
    parser.add_argument('--chunks', type=int, default=8000)
    parser.add_argument('--limit', type=int, default=80)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--output', default='evals/semantic-memory-v1.json')
    args = parser.parse_args()
    if args.worker:
        return worker(args)
    if not 1 <= args.chunks <= 20000 or not 1 <= args.limit <= 500 or not 1 <= args.repeats <= 10:
        parser.error('Invalid bounded fixture size, result limit or repeats')
    runs = []
    with tempfile.TemporaryDirectory(prefix='stratum-rss-') as folder:
        db = Path(folder)/'corpus.sqlite'
        snapshot = prepare(db,args.chunks)
        for trial in range(args.repeats):
            arms = ['materialized','streaming'] if trial%2==0 else ['streaming','materialized']
            for arm in arms:
                env = {**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1'}
                raw = subprocess.run([sys.executable,__file__,'--worker',arm,'--db',str(db),'--limit',str(args.limit),'--trial',f'{trial}-{arm}'],
                                     capture_output=True,text=True,timeout=120,env=env)
                if raw.returncode:
                    raise RuntimeError(raw.stderr)
                row = json.loads(raw.stdout)
                runs.append(row)
                print(dump({k:v for k,v in row.items() if k not in {'returned_ids','scores','stats'}}),flush=True)
    from statistics import median
    summary = {arm:{'median_peak_rss_bytes':median(r['peak_rss_bytes'] for r in runs if r['arm']==arm),
                   'median_seconds':median(r['seconds'] for r in runs if r['arm']==arm)} for arm in ['materialized','streaming']}
    summary['peak_rss_reduction'] = 1-summary['streaming']['median_peak_rss_bytes']/summary['materialized']['median_peak_rss_bytes']
    summary['identical_returned_ids'] = all(r['returned_ids']==runs[0]['returned_ids'] for r in runs)
    summary['identical_scores'] = all(r['scores']==runs[0]['scores'] for r in runs)
    root = Path(__file__).resolve().parent.parent
    report = {'suite':'semantic_search_algorithm_memory_ablation','python':platform.python_version(),'platform':platform.platform(),
              'chunks':args.chunks,'dimensions':384,'limit':args.limit,'repeats':args.repeats,'snapshot':snapshot,
              'source_hashes':{p:digest((root/p).read_bytes()) for p in ['stratum/semantic.py','stratum/store.py','evals/reference_semantic_materialized.py','evals/semantic_memory.py']},
              'summary':summary,'runs':runs,'provider_calls':0,'real_embedding_model_loaded':False,
              'limitations':['Own pre-change implementation, not a native competitor baseline.',
                             'Synthetic vectors isolate search, not semantic relevance or model inference RSS.',
                             'Fresh-process peak RSS includes runtime; OS filesystem cache is uncontrolled.',
                             'Same vector corpus and alternating arm order; all trials retained.']}
    Path(args.output).write_text(json.dumps(report,indent=2)+'\n')
    print(dump({'output':args.output,'summary':summary}),flush=True)
    if not summary['identical_returned_ids'] or not summary['identical_scores']:
        raise SystemExit('Retrieval equivalence gate failed')


if __name__ == '__main__':
    main()
