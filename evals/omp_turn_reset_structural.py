"""Paired OMP persistent versus per-turn reset on independent structural edits."""
from __future__ import annotations
import dataclasses
import hashlib
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import time
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / 'oh-my-pi/python/omp-rpc/src'))
from omp_rpc import RpcClient  # noqa: E402
from evals import omp_external_edit_pair as bench  # noqa: E402
from evals.omp_v10_lines_holdout import fixture  # noqa: E402
from evals.persistent_grade import manifest, edit_grade, cumulative_grade  # noqa: E402
IDS = (
    'identifier-identifier-multi-edit-006',
    'structural-move-distant-block-006',
    'structural-remove-case-label-002',
    'structural-swap-adjacent-lines-002',
    'structural-swap-if-else-002',
    'structural-swap-sibling-blocks-002',
    'structural-wrap-redundant-if-002',
    'structural-swap-sibling-blocks-014',
)
SYSTEM = ('Edit only the named TypeScript source to satisfy the user\'s exact instructions. '
          'Read relevant code, make the complete change, and keep the final answer short.')
BASE = ROOT / '.stratum/omp-turn-reset-structural'
PROTOCOL = ROOT / 'docs/audits/2026-09-23-omp-turn-reset-structural-protocol.json'
RESULTS = ROOT / 'docs/audits/2026-09-23-omp-turn-reset-structural-results.json'
def sha(data: bytes) -> str: return hashlib.sha256(data).hexdigest()
def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data,indent=2)+'\n')
def prepare() -> tuple[list[dict],dict[str,Path]]:
    if RESULTS.exists(): raise RuntimeError('Frozen structural reset pair already started')
    with tarfile.open(bench.ARCHIVE,'r:gz') as archive:
        tasks=[fixture(archive,i) for i in IDS]
    if len({t['name'] for t in tasks})!=len(tasks):raise RuntimeError('Duplicate target files')
    protocol={'schema':1,'kind':'omp_persistent_vs_turn_reset_structural_edit_pair',
        'model':'zai/glm-5.3-flash','thinking':'low',
        'archive_sha256':sha(bench.ARCHIVE.read_bytes()),
        'runner_sha256':sha(Path(__file__).read_bytes()),
        'rpc_client_sha256':sha((ROOT.parent/'oh-my-pi/python/omp-rpc/src/omp_rpc/client.py').read_bytes()),
        'system_sha256':sha(SYSTEM.encode()),
        'tasks':[{'id':t['id'],'file':t['name'],'prompt_sha256':sha(t['prompt'].encode()),
                  'source_sha256':sha(t['input']),'expected_sha256':sha(t['expected'])} for t in tasks],
        'arms':['persistent','reset'],
        'order':[[i,arm] for i in range(len(tasks)) for arm in
                 (('persistent','reset') if i%2==0 else ('reset','persistent'))],
        'grading':'Exact target bytes and all other files unchanged after each turn; cumulative repo state. Count every provider turn, attempt, tool call and reset time.',
        'scope':'Development reuse of eight previously measured independent single-file structural edits. Tests context boundary with full OMP tools, not implicit memory, multi-file coding, or global workload.'}
    if PROTOCOL.exists():
        if json.loads(PROTOCOL.read_text()) != protocol: raise RuntimeError('Frozen protocol differs')
    else:save(PROTOCOL,protocol)
    repos={}
    for arm in protocol['arms']:
        repo=Path(tempfile.mkdtemp(prefix=f'stratum-reset-structural-{arm}-'))
        repos[arm]=repo
        for t in tasks:(repo/t['name']).write_bytes(t['input'])
    save(BASE/'repos.json',{k:str(v) for k,v in repos.items()})
    save(RESULTS,{'schema':1,'protocol':str(PROTOCOL.relative_to(ROOT)),'rows':[]})
    return tasks,repos
def grade_cumulative(tasks:list[dict],index:int,after:dict)->bool:
    original={t['name']:sha(t['input']) for t in tasks}
    expected={t['name']:sha(t['expected']) for t in tasks}
    return cumulative_grade(after,original,expected,{t['name'] for t in tasks[:index+1]})
def run_turn(client:RpcClient,tasks:list[dict],index:int,arm:str,repo:Path)->dict:
    task=tasks[index]
    before=manifest(repo)
    started=time.monotonic()
    if arm=='reset' and index>0: client.new_session()
    turn=client.prompt_and_wait(task['prompt'],timeout=190)
    elapsed=round(time.monotonic()-started,3)
    raw=BASE/arm/f'turn-{index+1:02}.json'
    save(raw,{'events':[dataclasses.asdict(e) for e in turn.events]})
    messages=[e.message for e in turn.events if e.type=='message_end' and e.message.get('role')=='assistant']
    keys=('input','output','cacheRead','cacheWrite','totalTokens')
    usage={k:sum((m.get('usage') or {}).get(k,0) for m in messages) for k in keys}
    usage['estimated_cost_usd']=sum(((m.get('usage') or {}).get('cost') or {}).get('total',0) for m in messages)
    usage['provider_turns']=len(messages)
    valid=bool(messages) and all(m.get('provider')=='zai' and m.get('model')=='glm-5.3-flash' and
                                 all(k in (m.get('usage') or {}) for k in keys) for m in messages)
    after=manifest(repo)
    verdict=edit_grade(before,after,task['name'],sha(task['expected']))
    return {'turn':index+1,'task':task['id'],'arm':arm,
        'passed':valid and verdict['passed'],'model_valid':valid,'grade':verdict,
        'cumulative_passed':grade_cumulative(tasks,index,after),
        'usage':usage,'tool_calls':[e.tool_name for e in turn.events if e.type=='tool_execution_start'],
        'elapsed_seconds':elapsed,'raw':str(raw.relative_to(ROOT))}
def main()->None:
    tasks,repos=prepare();rows=[];clients={}
    try:
        for arm in ('persistent','reset'):
            client=RpcClient(model='zai/glm-5.3-flash',thinking='low',no_session=True,
                no_skills=True,no_rules=True,no_title=True,tools=('read','bash','edit','write'),
                extra_args=('--no-extensions','--system-prompt',SYSTEM,'--approval-mode','yolo'),
                cwd=repos[arm],request_timeout=190)
            client.__enter__();clients[arm]=client
        for i,arm in json.loads(PROTOCOL.read_text())['order']:
            print(json.dumps({'start':i+1,'arm':arm,'task':tasks[i]['id']}),flush=True)
            row=run_turn(clients[arm],tasks,i,arm,repos[arm]);rows.append(row)
            save(RESULTS,{'schema':1,'protocol':str(PROTOCOL.relative_to(ROOT)),'rows':rows})
            print(json.dumps({'end':i+1,'arm':arm,'passed':row['passed'],
                'tokens':row['usage']['totalTokens'],'seconds':row['elapsed_seconds']}),flush=True)
    finally:
        for client in clients.values():client.__exit__(None,None,None)
if __name__=='__main__':main()
