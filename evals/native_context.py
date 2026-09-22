"""Controlled native-runtime trace: model HTTP requests and client process RSS.

Uses actual Pi SDK, built-in read, and provider serialization. A loopback scripted
provider substitutes for reasoning, so this measures plumbing/context overhead,
NOT live model quality or comparative coding ability. Includes an efficient
first-line-read baseline, not only full-file reads.
"""
import argparse
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import threading
import time

from stratum.compiler import Compiler
from stratum.core import digest, dump, Meter
from stratum.session import Session
from stratum.store import Store


def stratum_worker(config):
    store = Store(Path(config['agent_dir'])/'state.sqlite')
    try:
        store.index('corpus', config['root'])
        model_config = Path(config['agent_dir'])/'model.json'
        model_config.write_text(dump({'endpoint':config['endpoint']+'/chat/completions','model':'fixture','key_env':'STRATUM_BENCH_KEY'}))
        session = Session(Compiler(store))
        answers = []
        for index, question in enumerate(config['questions']):
            result = session.run({'objective':question,'scopes':['corpus'],'budget':8000,'max_calls':3,
                                  'adapter':[sys.executable,'-m','stratum.model',str(model_config)]},
                                 Path(config['root']), f'question-{index}')
            if result['status'] != 'answered_unverified':
                raise RuntimeError(dump(result))
            answers.append(result['answer'])
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print(dump({'harness':'stratum','version':'working-tree','answers':answers,
                    'peak_rss_bytes':int(peak if sys.platform=='darwin' else peak*1024),
                    'runtime':sys.version.split()[0],'transport':'stdlib_http_to_loopback_fixture'}))
    finally:
        store.close()


def text_content(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return '\n'.join(part.get('text','') for part in value if isinstance(part,dict))
    return ''


def sample_tree(root_pid):
    raw = subprocess.run(['ps','-axo','pid=,ppid=,rss='],capture_output=True,text=True,timeout=5)
    rows = [tuple(map(int,line.split())) for line in raw.stdout.splitlines() if len(line.split())==3]
    owned = {root_pid}
    for _ in range(10):
        found = {pid for pid,ppid,_ in rows if ppid in owned}
        if found.issubset(owned):
            break
        owned.update(found)
    return sum(rss*1024 for pid,_,rss in rows if pid in owned)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker-config')
    parser.add_argument('--turns',type=int,default=12)
    parser.add_argument('--output',default='.stratum/native-context-v1')
    args = parser.parse_args()
    if args.worker_config:
        return stratum_worker(json.loads(Path(args.worker_config).read_text()))
    if not 1 <= args.turns <= 40:
        parser.error('Use 1..40 turns')
    output = Path(args.output).resolve()
    if output.exists():
        parser.error('Use a new output directory; prior evidence is never overwritten')
    output.mkdir(parents=True)
    root = output/'corpus'
    root.mkdir()
    questions, expected = [], []
    for index in range(args.turns):
        name = f'invoice_{index:03d}.txt'
        status = f'APPROVED_{index:03d}'
        text = f'invoice_{index:03d} STATUS: {status}\n'+'\n'.join(f'Archive entry {i}: routine background processing details; no active decision.' for i in range(180))+'\n'
        (root/name).write_text(text)
        questions.append(f'Read {name} and report its STATUS value exactly, with no other text.')
        expected.append(status)
    meter = Meter('cl100k_base')  # Common measurement process, not either client.
    requests, failures = [], []
    trace = gzip.open(output/'http-requests.jsonl.gz','wt')
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *values):
            pass

        def do_POST(self):
            try:
                length = int(self.headers.get('Content-Length','0'))
                if not 0 < length <= 4_000_000:
                    raise ValueError('Unexpected request size')
                raw = self.rfile.read(length)
                body = json.loads(raw)
                arm = self.path.split('/')[1]
                with lock:
                    number = len(requests)
                    record = {'arm':arm,'wire_bytes':len(raw),'wire_cl100k_units':meter.count(raw.decode()),
                              'request_hash':digest(raw),'messages':len(body.get('messages',[]))}
                    requests.append(record)
                    trace.write(dump({'measurement':record,'body':body})+'\n')
                    trace.flush()
                messages = body['messages']
                latest_user = next(m for m in reversed(messages) if m['role']=='user')
                supplied = text_content(latest_user['content'])
                if arm == 'stratum':
                    packet = json.loads(supplied)
                    found = next((e for e in packet['evidence'] if re.search(r'STATUS: (APPROVED_\d+)', e['text'])),None)
                    if not found:
                        answer = {'action':'abstain','reason':'Required fact not in supplied evidence'}
                    else:
                        answer = {'action':'answer','answer':re.search(r'STATUS: (APPROVED_\d+)',found['text'])[1],'citations':[found['ref']]}
                    content = dump(answer)
                    delta = {'role':'assistant','content':content}
                    finish = 'stop'
                elif messages[-1]['role'] == 'tool':
                    evidence = text_content(messages[-1]['content'])
                    match = re.search(r'STATUS: (APPROVED_\d+)',evidence)
                    content = match[1] if match else 'MISSING'
                    delta = {'role':'assistant','content':content}
                    finish = 'stop'
                else:
                    match = re.search(r'invoice_\d+\.txt',supplied)
                    if not match:
                        raise ValueError('Unexpected native model request; no scripted compaction or retries allowed')
                    params = {'path':match[0]}
                    if arm in {'pi_targeted', 'pi_targeted_fresh'}:
                        params.update(offset=1,limit=1)
                    delta = {'role':'assistant','tool_calls':[{'index':0,'id':f'call_{number}','type':'function',
                             'function':{'name':'read','arguments':dump(params)}}]}
                    content = ''
                    finish = 'tool_calls'
                # This estimate only feeds native context-window machinery. It
                # is NOT used as benchmark token usage or a billing receipt.
                estimated_input = (len(raw)+3)//4
                usage = {'prompt_tokens':estimated_input,'completion_tokens':20,'total_tokens':estimated_input+20}
                base = {'id':f'fixture-{number}','created':0,'model':'fixture'}
                if body.get('stream'):
                    parts = [{**base,'object':'chat.completion.chunk','choices':[{'index':0,'delta':delta,'finish_reason':None}]},
                             {**base,'object':'chat.completion.chunk','choices':[{'index':0,'delta':{},'finish_reason':finish}],'usage':usage}]
                    payload = ''.join('data: '+dump(p)+'\n\n' for p in parts)+'data: [DONE]\n\n'
                    content_type = 'text/event-stream'
                else:
                    payload = dump({**base,'object':'chat.completion','choices':[{'index':0,'message':{'role':'assistant','content':content},'finish_reason':finish}],'usage':usage})
                    content_type = 'application/json'
                self.send_response(200)
                self.send_header('Content-Type',content_type)
                self.send_header('Content-Length',str(len(payload.encode())))
                self.end_headers()
                self.wfile.write(payload.encode())
            except Exception as exc:
                failures.append(str(exc))
                self.send_error(500,str(exc))

    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread = threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    results = []
    try:
        for arm in ['pi_full','stratum','pi_targeted','pi_targeted_fresh']:
            agent = output/arm
            agent.mkdir()
            config = {'root':str(root),'agent_dir':str(agent),'questions':questions,
                      'fresh_session':arm == 'pi_targeted_fresh',
                      'endpoint':f'http://127.0.0.1:{server.server_port}/{arm}/v1'}
            path = agent/'config.json'
            path.write_text(dump(config))
            command = [sys.executable,__file__,'--worker-config',str(path)] if arm=='stratum' else ['node',str(Path(__file__).with_name('native_pi_worker.mjs')),str(path)]
            env = {key:value for key,value in os.environ.items() if key in {'PATH','LANG','LC_ALL','TMPDIR'}}
            env.update(STRATUM_BENCH_KEY='loopback-fixture-not-a-secret',PYTHONDONTWRITEBYTECODE='1')
            started = time.monotonic()
            with (agent/'stdout.json').open('w') as out, (agent/'stderr.log').open('w') as err:
                process = subprocess.Popen(command,stdout=out,stderr=err,env=env,start_new_session=True)
                tree_peak, samples = 0, 0
                while process.poll() is None:
                    tree_peak = max(tree_peak,sample_tree(process.pid))
                    samples += 1
                    if time.monotonic()-started > 120:
                        import signal
                        os.killpg(process.pid,signal.SIGKILL)
                        process.wait()
                        break
                    time.sleep(0.02)
            if process.returncode:
                result = {'arm':arm,'exit_code':process.returncode,'error':(agent/'stderr.log').read_text()[-5000:]}
            else:
                result = json.loads((agent/'stdout.json').read_text())
                result.update(arm=arm,answers_correct=result['answers']==expected)
            measured = [r for r in requests if r['arm']==arm]
            result.update(sampled_tree_peak_rss_bytes=tree_peak,rss_samples=samples,
                          seconds=round(time.monotonic()-started,3),model_http_requests=len(measured),
                          wire_cl100k_units=sum(r['wire_cl100k_units'] for r in measured),
                          wire_bytes=sum(r['wire_bytes'] for r in measured))
            results.append(result)
            print(dump(result),flush=True)
    finally:
        server.shutdown()
        server.server_close()
        trace.close()
    source_root = Path(__file__).resolve().parent.parent
    report = {'suite':'native_runtime_scripted_lookup_trace','turns':args.turns,'remote_model_calls':0,
              'requests':requests,'results':results,'server_errors':failures,
              'source_hashes':{str(p.relative_to(source_root)):digest(p.read_bytes()) for p in [*sorted((source_root/'stratum').glob('*.py')),Path(__file__).resolve(),Path(__file__).with_name('native_pi_worker.mjs')]},
              'limitations':['Actual native Pi SDK/read/provider path, but model decisions are scripted, not live reasoning.',
                             'Wire JSON cl100k units are not provider-billed input tokens; request framing is included.',
                             'Client RSS excludes the shared loopback model/measurement server, as remote model service memory would be excluded.',
                             'Peak process RSS and sampled process-tree RSS are separate; sampling can miss short-lived peaks.',
                             'Independent lookup questions in one native session; Stratum retains source/audit storage but compiles each objective separately.',
                             'pi_targeted_fresh resets native Pi session state per independent question; runtime/provider setup is reused.',
                             'Read-only SDK configuration with discovery disabled and default system prompt; not native interactive CLI defaults.',
                             'Only Pi compared here; does not establish superiority over all harnesses or coding quality.']}
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    if failures or not all(r.get('answers_correct') for r in results):
        raise SystemExit('Native comparison outcome gate failed; failed rows retained')


if __name__ == '__main__':
    main()
