// Native Pi SDK + built-in read tool + stock provider serialization.
// The only replacement is the deterministic loopback model server.
import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const config = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const pkg = resolve(here, '../integrations/node_modules/@earendil-works/pi-coding-agent');
const { createAgentSession } = await import(pathToFileURL(resolve(pkg, 'dist/core/sdk.js')));
const { ModelRuntime } = await import(pathToFileURL(resolve(pkg, 'dist/core/model-runtime.js')));
const { SessionManager } = await import(pathToFileURL(resolve(pkg, 'dist/core/session-manager.js')));
const { SettingsManager } = await import(pathToFileURL(resolve(pkg, 'dist/core/settings-manager.js')));
const { createExtensionRuntime } = await import(pathToFileURL(resolve(pkg, 'dist/core/extensions/loader.js')));
const runtime = await ModelRuntime.create({authPath:resolve(config.agent_dir,'auth.json'),
  modelsPath:null,modelsStorePath:resolve(config.agent_dir,'models.sqlite'),allowModelNetwork:false,refreshOnCreate:false});
runtime.registerProvider('stratum-local-benchmark', {baseUrl:config.endpoint,apiKey:'loopback-fixture-not-a-secret',
  api:'openai-completions',models:[{id:'fixture',name:'Controlled fixture',reasoning:false,input:['text'],
    contextWindow:200000,maxTokens:4096,cost:{input:0,output:0,cacheRead:0,cacheWrite:0}}]});
const resourceLoader = {
  getExtensions:()=>({extensions:[],errors:[],runtime:createExtensionRuntime()}),
  getSkills:()=>({skills:[],diagnostics:[]}), getPrompts:()=>({prompts:[],diagnostics:[]}),
  getThemes:()=>({themes:[],diagnostics:[]}), getAgentsFiles:()=>({agentsFiles:[]}),
  getSystemPrompt:()=>undefined, getSystemPromptSource:()=>undefined,
  getAppendSystemPrompt:()=>[], getAppendSystemPromptSources:()=>[],
  extendResources:()=>{}, reload:async()=>{},
};
const settings = SettingsManager.inMemory({retry:{enabled:false},compaction:{enabled:true}});
const createSession = () => createAgentSession({cwd:config.root,agentDir:config.agent_dir,
  modelRuntime:runtime,model:runtime.getModel('stratum-local-benchmark','fixture'),thinkingLevel:'off',
  resourceLoader,tools:['read'],sessionManager:SessionManager.inMemory(config.root),settingsManager:settings});
let session;
const answers = [];
let current = '';
const subscribe = () => session.subscribe(event=>{
  if(event.type==='message_end' && event.message.role==='assistant') {
    const text=event.message.content.filter(c=>c.type==='text').map(c=>c.text).join('');
    if(text) current=text;
  }
});
try {
  for(const question of config.questions) {
    if (!session || config.fresh_session) {
      session?.dispose();
      ({session} = await createSession());
      subscribe();
    }
    current='';
    await session.prompt(question);
    answers.push(current);
  }
  console.log(JSON.stringify({harness:'pi',version:JSON.parse(readFileSync(resolve(pkg,'package.json'),'utf8')).version,
    answers,peak_rss_bytes:process.resourceUsage().maxRSS*1024,
    runtime:process.version,transport:'stock_openai_completions_to_loopback_fixture',
    compaction_enabled:true,history:config.fresh_session?'fresh_per_question':'persistent',tools:['read']}));
} finally { session?.dispose(); }
