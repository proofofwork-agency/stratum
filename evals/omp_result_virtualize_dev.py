"""Paired coding development test of immediate read-result virtualization."""
from __future__ import annotations
import dataclasses,hashlib,json,sys,tarfile,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT.parent/'oh-my-pi/python/omp-rpc/src'))
from omp_rpc import RpcClient  # noqa: E402
from evals import omp_external_edit_pair as bench  # noqa: E402
from evals.omp_v10_lines_holdout import fixture  # noqa: E402
from evals.persistent_grade import manifest,edit_grade  # noqa: E402
IDS=('structural-swap-adjacent-lines-002','structural-swap-sibling-blocks-002')
HOOK=ROOT/'integrations/omp-result-virtualize-dev.ts'
BASE=ROOT/'.stratum/omp-result-virtualize-dev'
PROTOCOL=ROOT/'docs/audits/2026-09-23-omp-result-virtualize-dev-protocol.json'
RESULTS=ROOT/'docs/audits/2026-09-23-omp-result-virtualize-dev-results.json'
SYSTEM='Edit only the named TypeScript source to satisfy the user\'s exact instructions. Read relevant code, make the complete change, and keep the final answer short.'
def sha(b:bytes)->str:return hashlib.sha256(b).hexdigest()
def save(path:Path,value:dict):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=2)+'\n')
def main():
 if RESULTS.exists():raise RuntimeError('Frozen development pair already recorded')
 with tarfile.open(bench.ARCHIVE,'r:gz') as a:tasks=[fixture(a,i) for i in IDS]
 protocol={'schema':1,'kind':'omp_immediate_read_result_virtualization_development_pair','model':'zai/glm-5.3-flash','thinking':'low','archive_sha256':sha(bench.ARCHIVE.read_bytes()),'hook_sha256':sha(HOOK.read_bytes()),'runner_sha256':sha(Path(__file__).read_bytes()),'system_sha256':sha(SYSTEM.encode()),'tasks':[{'id':t['id'],'source_sha256':sha(t['input']),'expected_sha256':sha(t['expected']),'prompt_sha256':sha(t['prompt'].encode())} for t in tasks],'arms':['ordinary','virtualized'],'order':[[i,arm] for i in range(len(tasks)) for arm in (('ordinary','virtualized') if i%2==0 else ('virtualized','ordinary'))],'grading':'Exact target bytes and all other files unchanged; all attempts and reported usage retained.','scope':'Two previously used 10 KB structural edits, development reuse, not a fresh holdout or global workload.'}
 if PROTOCOL.exists():
  if json.loads(PROTOCOL.read_text())!=protocol:raise RuntimeError('Frozen protocol differs')
 else:save(PROTOCOL,protocol)
 save(RESULTS,{'schema':1,'protocol':str(PROTOCOL.relative_to(ROOT)),'rows':[]});rows=[]
 for i,arm in protocol['order']:
  task=tasks[i]
  with tempfile.TemporaryDirectory(prefix='stratum-virtualized-edit-') as td:
   repo=Path(td);(repo/task['name']).write_bytes(task['input']);before=manifest(repo)
   extra=['--no-extensions','--system-prompt',SYSTEM,'--approval-mode','yolo']
   if arm=='virtualized':extra+=['--extension',str(HOOK)]
   with RpcClient(model='zai/glm-5.3-flash',thinking='low',no_session=True,no_skills=True,no_rules=True,no_title=True,tools=('read','bash','edit','write'),extra_args=tuple(extra),cwd=repo,request_timeout=190) as client:
    start=time.monotonic();turn=client.prompt_and_wait(task['prompt'],timeout=190);elapsed=round(time.monotonic()-start,3)
   raw=BASE/arm/f'turn-{i+1}.json';save(raw,{'events':[dataclasses.asdict(e) for e in turn.events]})
   messages=[e.message for e in turn.events if e.type=='message_end' and e.message.get('role')=='assistant'];keys=('input','output','cacheRead','cacheWrite','totalTokens')
   usage={k:sum((m.get('usage') or {}).get(k,0) for m in messages) for k in keys};usage['estimated_cost_usd']=sum(((m.get('usage') or {}).get('cost') or {}).get('total',0) for m in messages);usage['provider_turns']=len(messages)
   valid=bool(messages) and all(m.get('provider')=='zai' and m.get('model')=='glm-5.3-flash' for m in messages)
   verdict=edit_grade(before,manifest(repo),task['name'],sha(task['expected']))
   tools=[e.tool_name for e in turn.events if e.type=='tool_execution_start']
   read_sizes=[sum(len(b.get('text','')) for b in e.result.get('content',[]) if b.get('type')=='text') for e in turn.events if e.type=='tool_execution_end' and e.tool_name=='read']
   row={'turn':i+1,'task':task['id'],'arm':arm,'passed':valid and verdict['passed'],'model_valid':valid,'grade':verdict,'usage':usage,'elapsed_seconds':elapsed,'tool_calls':tools,'read_result_chars':read_sizes,'raw':str(raw.relative_to(ROOT))}
   rows.append(row);save(RESULTS,{'schema':1,'protocol':str(PROTOCOL.relative_to(ROOT)),'rows':rows});print(json.dumps({'task':task['id'],'arm':arm,'passed':row['passed'],'tokens':usage['totalTokens'],'seconds':elapsed,'tools':tools}),flush=True)
if __name__=='__main__':main()
