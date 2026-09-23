"""Privacy-preserving token-weighted OMP user-turn tool profile census."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime,timezone
import json
from pathlib import Path
from evals.omp_session_census import category
SOURCE_TOOLS={'read','grep','glob','find','ls'}
COMMAND_TOOLS={'bash','edit','write','patch','apply_patch'}
def parse(path:Path)->dict|None:
    cwd='';turns=[];current=None
    try:
        with path.open() as stream:
            for line in stream:
                event=json.loads(line)
                if event.get('type')=='session':cwd=event.get('cwd') or ''
                if event.get('type')!='message':continue
                message=event.get('message') or {};role=message.get('role')
                if role=='user':
                    current={'tokens':Counter(),'cost':0.0,'tools':Counter(),'provider_turns':0}
                    turns.append(current)
                elif role=='assistant' and current is not None:
                    current['provider_turns']+=1
                    usage=message.get('usage') or {}
                    for key in ('input','output','cacheRead','cacheWrite','totalTokens'):
                        current['tokens'][key]+=usage.get(key,0) or 0
                    current['cost']+=((usage.get('cost') or {}).get('total',0) or 0)
                    for block in message.get('content') or []:
                        if isinstance(block,dict) and block.get('type')=='toolCall':
                            current['tools'][block.get('name') or 'unknown']+=1
    except (OSError,ValueError,TypeError):return None
    return {'cwd':cwd,'turns':turns} if cwd and turns else None
def classify(turn:dict)->str:
    tools=set(turn['tools'])
    if tools & COMMAND_TOOLS:return 'command_or_edit'
    if not tools:return 'tool_free'
    if tools <= SOURCE_TOOLS:return 'source_only'
    return 'other_tools'
def aggregate(records:list[dict])->dict:
    out={name:{'user_turns':0,'provider_turns':0,'logical_tokens':0,'uncached_input_output':0,'cache_read':0,'estimated_cost_usd':0.0,'tool_calls':0} for name in ('command_or_edit','tool_free','source_only','other_tools')}
    for record in records:
        for turn in record['turns']:
            if not turn['provider_turns']:continue
            lane=out[classify(turn)]
            lane['user_turns']+=1;lane['provider_turns']+=turn['provider_turns']
            lane['logical_tokens']+=turn['tokens']['totalTokens']
            lane['uncached_input_output']+=turn['tokens']['input']+turn['tokens']['output']
            lane['cache_read']+=turn['tokens']['cacheRead']
            lane['estimated_cost_usd']+=turn['cost'];lane['tool_calls']+=sum(turn['tools'].values())
    total=sum(v['logical_tokens'] for v in out.values())
    for lane in out.values():
        lane['share_of_attributed_logical_tokens']=round(lane['logical_tokens']/total,6) if total else 0
        lane['estimated_cost_usd']=round(lane['estimated_cost_usd'],6)
    return {'attributed_logical_tokens':total,'lanes':out}
def main()->None:
    parser=argparse.ArgumentParser();parser.add_argument('--sessions',type=Path,default=Path.home()/'.omp/agent/sessions');parser.add_argument('--project-root',type=Path,default=Path.home()/'projects/proofofworks');parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    paths=sorted(args.sessions.rglob('*.jsonl'))
    rows=[record for p in paths if (record:=parse(p)) is not None]
    project=[r for r in rows if category(r,args.project_root)=='project']
    ranked=sorted(project,key=lambda r:sum(t['tokens']['totalTokens'] for t in r['turns']),reverse=True)
    report={'schema':1,'kind':'local_omp_user_turn_tool_profile_census','generated_utc':datetime.now(timezone.utc).isoformat(),
       'coverage':{'files_seen':len(paths),'valid_sessions_with_user_turns':len(rows),'project_sessions':len(project)},
       'all_project':aggregate(project),'top_ten_sessions':aggregate(ranked[:10]),
       'limits':['Assistant usage is attributed to the most recent user message in each file; sessions without a preceding user message are omitted.',
                 'A read-only tool profile does not prove a user turn is independent of prior context or safe to reset.',
                 'A command or edit tool call does not prove the task cannot be optimized by other means.',
                 'Local convenience sample with historical experiments; no prompts, source, paths, or session IDs retained.']}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'coverage':report['coverage'],'all_project':report['all_project'],'top_ten_sessions':report['top_ten_sessions']},indent=2))
if __name__=='__main__':main()
