"""Controlled paired edit probe that makes the OMP read-result hook observable."""
from __future__ import annotations
import dataclasses,hashlib,json,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT.parent/'oh-my-pi/python/omp-rpc/src'))
from omp_rpc import RpcClient  # noqa: E402
from evals.persistent_grade import manifest,edit_grade  # noqa: E402
HOOK=ROOT/'integrations/omp-result-virtualize-dev.ts'
BASE=ROOT/'.stratum/omp-result-virtualize-coding-probe'
PROTOCOL=ROOT/'docs/audits/2026-09-23-omp-result-virtualize-coding-probe-protocol.json'
RESULTS=ROOT/'docs/audits/2026-09-23-omp-result-virtualize-coding-probe-results.json'
SYSTEM='Edit only the named TypeScript source. Use read to inspect that file before editing. Make the exact requested replacement, then finish briefly.'
def sha(b:bytes)->str:return hashlib.sha256(b).hexdigest()
def save(path:Path,value:dict):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,indent=2)+'\n')
def task(index:int)->dict:
 name=f'module-{index:02}.ts'
 old,new=([('export const FEATURE_GATE = false;','export const FEATURE_GATE = true;'),('export function budget(n: number) { return n * 3; }','export function budget(n: number) { return n * 4; }')][index-1])
 lines=[f'// filler {i:03}: stable source context for routing, reference, validation, and imports.' for i in range(1,301)]
 lines[190 if index==1 else 257]=old
 source='\n'.join(lines)+'\n';expected=source.replace(old,new)
 prompt=f'Read {name}. Replace the exact line `{old}` with `{new}`. Change nothing else.'
 return {'id':f'edit-{index:02}','name':name,'prompt':prompt,'source':source.encode(),'expected':expected.encode()}
def main():
 if RESULTS.exists():raise RuntimeError('Frozen probe already started')
 tasks=[task(1),task(2)]
 protocol={'schema':1,'kind':'forced_full_read_tool_result_virtualization_coding_probe','model':'zai/glm-5.3-flash','thinking':'low','hook_sha256':sha(HOOK.read_bytes()),'runner_sha256':sha(Path(__file__).read_bytes()),'system_sha256':sha(SYSTEM.encode()),'tasks':[{'id':t['id'],'source_sha256':sha(t['source']),'expected_sha256':sha(t['expected']),'prompt_sha256':sha(t['prompt'].encode())} for t in tasks],'arms':['ordinary','virtualized'],'order':[[0,'ordinary'],[0,'virtualized'],[1,'virtualized'],[1,'ordinary']],'grading':'Exact target bytes, other files unchanged. All attempts, read result sizes and usage retained.','scope':'Authored TypeScript files force full read before exact edit; development mechanism probe, not natural coding workload or global evidence.'}
 if PROTOCOL.exists():
  if json.loads(PROTOCOL.read_text())!=protocol:raise RuntimeError('Frozen protocol differs')
 else:save(PROTOCOL,protocol)
 rows=[];save(RESULTS,{'schema':1,'protocol':str(PROTOCOL.relative_to(ROOT)),'rows':rows})
 for i,arm in protocol['order']:
  t=tasks[i]
  with tempfile.TemporaryDirectory(prefix='stratum-virtualized-probe-') as td:
   repo=Path(td);(repo/t['name']).write_bytes(t['source']);before=manifest(repo)
   args=['--no-extensions','--system-prompt',SYSTEM,'--approval-mode','yolo']
   if arm=='virtualized':args+=['--extension',str(HOOK)]
   with RpcClient(model='zai/glm-5.3-flash',thinking='low',no_session=True,no_skills=True,no_rules=True,no_title=True,tools=('read','edit'),extra_args=tuple(args),cwd=repo,request_timeout=180) as client:
    start=time.monotonic();turn=client.prompt_and_wait(t['prompt'],timeout=180);elapsed=round(time.monotonic()-start,3)
   raw=BASE/arm/f'turn-{i+1}.json';save(raw,{'events':[dataclasses.asdict(e) for e in turn.events]})
   messages=[e.message for e in turn.events if e.type=='message_end' and e.message.get('role')=='assistant'];keys=('input','output','cacheRead','cacheWrite','totalTokens')
   usage={k:sum((m.get('usage') or {}).get(k,0) for m in messages) for k in keys};usage['estimated_cost_usd']=sum(((m.get('usage') or {}).get('cost') or {}).get('total',0) for m in messages);usage['provider_turns']=len(messages)
   tools=[e.tool_name for e in turn.events if e.type=='tool_execution_start']
   read_sizes=[sum(len(b.get('text','')) for b in e.result.get('content',[]) if b.get('type')=='text') for e in turn.events if e.type=='tool_execution_end' and e.tool_name=='read']
   grade=edit_grade(before,manifest(repo),t['name'],sha(t['expected']))
   row={'task':t['id'],'arm':arm,'passed':grade['passed'],'grade':grade,'usage':usage,'elapsed_seconds':elapsed,'tool_calls':tools,'read_result_chars':read_sizes,'raw':str(raw.relative_to(ROOT))}
   rows.append(row);save(RESULTS,{'schema':1,'protocol':str(PROTOCOL.relative_to(ROOT)),'rows':rows});print(json.dumps({'task':t['id'],'arm':arm,'passed':row['passed'],'tokens':usage['totalTokens'],'seconds':elapsed,'read_chars':read_sizes,'tools':tools}),flush=True)
if __name__=='__main__':main()
