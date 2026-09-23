// Restricted OMP SDK inference: no file, shell, extension or MCP tools.
// Reads {model, system, prompt} on stdin and emits OMP-style JSONL events.
import { existsSync, realpathSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

function installedPackage() {
  if (process.env.STRATUM_OMP_PACKAGE) return resolve(process.env.STRATUM_OMP_PACKAGE);
  for (const folder of (process.env.PATH || "").split(":")) {
    const executable = join(folder, "omp");
    if (!existsSync(executable)) continue;
    const root = dirname(dirname(realpathSync(executable)));
    if (existsSync(join(root, "src/index.ts"))) return root;
  }
  throw new Error("Installed OMP package not found; set STRATUM_OMP_PACKAGE");
}

let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const request = JSON.parse(raw);
if (typeof request.model !== "string" || typeof request.system !== "string" || typeof request.prompt !== "string") {
  throw new Error("model, system and prompt are required strings");
}
const permittedTools = new Set(["read", "grep", "bash", "edit", "write"]);
const toolNames = request.tools ?? [];
if (!Array.isArray(toolNames) || toolNames.some(name => typeof name !== "string" || !permittedTools.has(name))) {
  throw new Error("tools must be a subset of read, grep, bash, edit, write");
}
const cwd = request.cwd ? resolve(request.cwd) : process.cwd();
if (!existsSync(cwd)) throw new Error("working directory does not exist");
const slash = request.model.indexOf("/");
if (slash <= 0) throw new Error("model must be provider/model");
const provider = request.model.slice(0, slash);
const id = request.model.slice(slash + 1);
const pkg = installedPackage();
const { createAgentSession, discoverAuthStorage, ModelRegistry, Settings } = await import(pathToFileURL(join(pkg, "src/index.ts")).href);
const authStorage = await discoverAuthStorage();
const settings = await Settings.init({ cwd });
const modelRegistry = new ModelRegistry(authStorage);
await modelRegistry.refresh();
const model = modelRegistry.find(provider, id);
if (!model) throw new Error(`OMP model ${request.model} is unavailable`);
const { session } = await createAgentSession({
  cwd, authStorage, modelRegistry, settings, model, thinkingLevel: "low",
  systemPrompt: [request.system], toolNames, restrictToolNames: true,
  skills: [], rules: [], contextFiles: [], promptTemplates: [], slashCommands: [],
  disableExtensionDiscovery: true, enableMCP: false, enableIrc: false,
  enableLsp: false, hasUI: false, autoApprove: request.autoApprove === true,
});
const report = event => {
  if (event.type === "message_end" || event.type === "tool_execution_start") {
    process.stdout.write(JSON.stringify(event) + "\n");
  }
};
const unsubscribe = session.subscribe(report);
try {
  await session.prompt(request.prompt);
} finally {
  unsubscribe();
  await session.dispose();
}
