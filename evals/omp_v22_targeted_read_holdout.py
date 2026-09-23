"""Frozen paired holdout test of 8 KB source_read vs line-targeted excerpt."""
from __future__ import annotations
import hashlib, json, os, pathlib, subprocess, sys, tarfile, tempfile, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from evals import omp_external_edit_pair as bench
from evals.omp_v10_lines_holdout import fixture
ROOT = pathlib.Path(__file__).resolve().parents[1]
IDS = ('structural-remove-case-label-001', 'structural-remove-case-label-006')
SCRIPTS = {'8k': ROOT/'stratum/omp_guarded.mjs', 'targeted': ROOT/'stratum/omp_guarded_v22_dev.mjs'}
OUT = ROOT/'docs/audits/2026-09-23-omp-v22-targeted-read-holdout.json'
def sha(b): return hashlib.sha256(b).hexdigest()
def main():
    if OUT.exists(): raise RuntimeError('Frozen holdout already recorded')
    with tarfile.open(bench.ARCHIVE,'r:gz') as a: tasks=[fixture(a,i) for i in IDS]
    rows=[]
    protocol={'schema':1,'kind':'targeted_read_unseen_holdout_pair','tasks':[{'id':t['id'],'input_sha256':sha(t['input']),'expected_sha256':sha(t['expected']),'prompt_sha256':sha(t['prompt'].encode())} for t in tasks], 'script_sha256':{k:sha(v.read_bytes()) for k,v in SCRIPTS.items()},'runner_sha256':sha(pathlib.Path(__file__).read_bytes()),'model':'zai/glm-5.3-flash','scope':'Previously unused large-file structural edits selected by file size greater than 8 KB and prompt Around line N syntax without inspecting expected bytes; two-task holdout, not global evidence.'}
    OUT.write_text(json.dumps({'protocol':protocol,'rows':rows},indent=2)+'\n')
    for i,t in enumerate(tasks):
        for arm in (('8k','targeted') if i%2==0 else ('targeted','8k')):
            with tempfile.TemporaryDirectory(prefix='stratum-read-cap-') as td:
                repo=pathlib.Path(td);(repo/t['name']).write_bytes(t['input'])
                req={'model':'zai/glm-5.3-flash','prompt':t['prompt'],'cwd':str(repo),'writable':[t['name']]}
                start=time.monotonic();p=subprocess.run(['bun',str(SCRIPTS[arm])],input=json.dumps(req),text=True,capture_output=True,cwd=ROOT,timeout=150);elapsed=time.monotonic()-start
                usage,tools,valid=bench.parse_events(p.stdout)
                row={'task':t['id'],'arm':arm,'passed':p.returncode==0 and valid and (repo/t['name']).read_bytes()==t['expected'],'returncode':p.returncode,'elapsed_seconds':round(elapsed,3),'usage':usage,'tools':tools,'stderr_excerpt':p.stderr[:500]}
                rows.append(row);OUT.write_text(json.dumps({'protocol':protocol,'rows':rows},indent=2)+'\n');print(json.dumps({k:row[k] for k in ('task','arm','passed','elapsed_seconds','tools')}),flush=True)
if __name__=='__main__':main()
