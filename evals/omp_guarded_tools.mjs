// Experimental OMP SDK coding agent with only root-bound, audited file tools.
// It cannot invoke the shell, MCP, extensions, or built-in file tools.
import { createHash } from "node:crypto";
import { existsSync, realpathSync } from "node:fs";
import { lstat, readFile, readdir, rename, writeFile } from "node:fs/promises";
import { dirname, join, posix, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";

function installedPackage() {
  if (process.env.STRATUM_OMP_PACKAGE) return resolve(process.env.STRATUM_OMP_PACKAGE);
  for (const folder of (process.env.PATH || "").split(":")) {
    const executable = join(folder, "omp");
    if (!existsSync(executable)) continue;
    const root = dirname(dirname(realpathSync(executable)));
    if (existsSync(join(root, "src/index.ts"))) return root;
  }
  throw new Error("Installed OMP package not found");
}

const sha = data => createHash("sha256").update(data).digest("hex");
const result = text => ({ content: [{ type: "text", text }] });
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const request = JSON.parse(raw);
if (!request || typeof request !== "object" || typeof request.model !== "string" ||
    typeof request.prompt !== "string" || typeof request.cwd !== "string" ||
    !Array.isArray(request.writable) || request.writable.some(p => typeof p !== "string")) {
  throw new Error("model, prompt, cwd and writable are required");
}
const root = realpathSync(resolve(request.cwd));
const writable = new Set(request.writable);
const pkg = installedPackage();
const { createAgentSession, discoverAuthStorage, ModelRegistry, Settings } =
  await import(pathToFileURL(join(pkg, "src/index.ts")).href);
const string = { type: "string" };
const object = properties => ({ type: "object", properties, required: Object.keys(properties), additionalProperties: false });

async function boundedPath(relative, forWrite = false) {
  if (typeof relative !== "string" || !relative || relative.includes("\\") ||
      relative.startsWith("/") || posix.normalize(relative) !== relative ||
      relative.split("/").some(part => !part || part === "." || part === "..")) {
    throw new Error("Use an exact relative path inside the candidate");
  }
  if (forWrite && !writable.has(relative)) throw new Error("Path is not writable");
  const absolute = resolve(root, relative);
  if (!absolute.startsWith(root + sep)) throw new Error("Path escapes candidate");
  let current = root;
  const parts = relative.split("/");
  for (let i = 0; i < parts.length; i++) {
    current = join(current, parts[i]);
    try {
      const info = await lstat(current);
      if (info.isSymbolicLink() || (i < parts.length - 1 && !info.isDirectory())) {
        throw new Error("Symlink or non-directory path refused");
      }
    } catch (error) {
      if (error.code !== "ENOENT" || i < parts.length - 1) throw error;
    }
  }
  return absolute;
}

const tools = [
  {
    name: "source_read", label: "Read candidate source", approval: "read", loadMode: "essential",
    description: "Read one candidate file by relative path. Returns exact SHA-256 and numbered source; at most 60 KB.",
    parameters: object({ path: string }),
    async execute(_id, args) {
      try {
        const path = await boundedPath(args.path);
        const bytes = await readFile(path);
        if (bytes.length > 60_000) return result("File exceeds 60 KB; use source_search to locate a smaller file.");
        const lines = bytes.toString("utf8").split("\n").map((line, i) => `${i + 1}: ${line}`).join("\n");
        return result(`${args.path} SHA-256 ${sha(bytes)}\n${lines}`);
      } catch (error) { return result(`Read rejected: ${error.message}`); }
    },
  },
  {
    name: "source_search", label: "Search candidate source", approval: "read", loadMode: "essential",
    description: "Find a literal in candidate files. Returns at most 40 matching path:line entries; no shell.",
    parameters: object({ literal: { type: "string", minLength: 1, maxLength: 200 } }),
    async execute(_id, args) {
      const matches = [];
      const queue = [""];
      let visited = 0;
      while (queue.length && matches.length < 40 && visited < 3000) {
        const relative = queue.shift();
        const folder = relative ? await boundedPath(relative) : root;
        for (const entry of await readdir(folder, { withFileTypes: true })) {
          if (entry.name.startsWith(".") || entry.name === "node_modules") continue;
          const next = relative ? `${relative}/${entry.name}` : entry.name;
          if (entry.isSymbolicLink()) continue;
          if (entry.isDirectory()) { queue.push(next); continue; }
          if (!entry.isFile()) continue;
          visited++;
          const path = await boundedPath(next);
          const info = await lstat(path);
          if (info.size > 100_000) continue;
          const lines = (await readFile(path, "utf8")).split("\n");
          for (let i = 0; i < lines.length && matches.length < 40; i++) {
            if (lines[i].includes(args.literal)) matches.push(`${next}:${i + 1}: ${lines[i].slice(0, 240)}`);
          }
        }
      }
      return result(matches.length ? matches.join("\n") : "No match in scanned candidate files.");
    },
  },
  {
    name: "source_edit", label: "Edit candidate source", approval: "write", loadMode: "essential",
    description: "Replace one exact, unique substring in an allowed file. Requires the SHA-256 returned by source_read.",
    parameters: object({ path: string, version: string, find: { type: "string", minLength: 1 }, replace: string }),
    async execute(_id, args) {
      try {
        const path = await boundedPath(args.path, true);
        const bytes = await readFile(path);
        if (sha(bytes) !== args.version) throw new Error("Source version changed; reread it");
        const before = bytes.toString("utf8");
        const first = before.indexOf(args.find);
        if (first < 0 || before.indexOf(args.find, first + 1) >= 0) throw new Error("Find text must occur exactly once");
        const after = before.slice(0, first) + args.replace + before.slice(first + args.find.length);
        if (Buffer.byteLength(after) > 2_000_000) throw new Error("Edited file exceeds 2 MB");
        const staged = `${path}.stratum-${process.pid}.tmp`;
        try { await writeFile(staged, after, { flag: "wx" }); await rename(staged, path); }
        catch (error) { throw error; }
        return result(`Edited ${args.path}; new SHA-256 ${sha(after)}`);
      } catch (error) { return result(`Edit rejected: ${error.message}`); }
    },
  },
];
const slash = request.model.indexOf("/");
if (slash <= 0) throw new Error("model must be provider/model");
const authStorage = await discoverAuthStorage();
const settings = await Settings.init({ cwd: root });
const registry = new ModelRegistry(authStorage);
await registry.refresh();
const model = registry.find(request.model.slice(0, slash), request.model.slice(slash + 1));
if (!model) throw new Error(`OMP model ${request.model} is unavailable`);
const { session } = await createAgentSession({
  cwd: root, authStorage, modelRegistry: registry, settings, model, thinkingLevel: "low",
  systemPrompt: [`You are a coding assistant. Candidate files you may edit: ${request.writable.join(", ")}. Use source_read({path}) to read one; source_search({literal}) to find a literal; source_edit({path,version,find,replace}) to make a guarded edit. The only executable tools are those three. Read relevant files, make the smallest correct change, then finish briefly. No shell or test runner is available; the parent verifies separately.`],
  customTools: tools, toolNames: tools.map(tool => tool.name),
  restrictToolNames: true, allowRestrictedCustomTools: true,
  skills: [], rules: [], contextFiles: [], promptTemplates: [], slashCommands: [],
  disableExtensionDiscovery: true, enableMCP: false, enableIrc: false,
  enableLsp: false, hasUI: false, autoApprove: true,
});
const unsubscribe = session.subscribe(event => {
  if (event.type === "message_end" || event.type === "tool_execution_start") {
    process.stdout.write(JSON.stringify(event) + "\n");
  }
});
try { await session.prompt(request.prompt); }
finally { unsubscribe(); await session.dispose(); }
