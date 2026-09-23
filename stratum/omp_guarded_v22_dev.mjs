// Experimental OMP SDK coding agent with only root-bound, audited file tools.
// It cannot invoke the shell, MCP, extensions, or built-in file tools.
import { createHash } from "node:crypto";
import { existsSync, realpathSync } from "node:fs";
import { lstat, readFile, readdir, rename, unlink, writeFile } from "node:fs/promises";
import { dirname, join, posix, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { removeAdjacentDuplicate } from "./omp_duplicate_op.mjs";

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
const objectiveTerms = [...new Set((request.prompt.toLowerCase().match(/[a-z]{4,}/g) || [])
  .filter(term => !["this", "that", "these", "those", "only", "file", "files", "source", "edit",
                    "with", "from", "into", "while", "must", "then", "still", "named", "keep"].includes(term))
  .map(term => term.slice(0, 5)))];
function relatedImports(lines, startLine) {
  if (startLine <= 80) return "";
  const found = [];
  for (let i = 0; i < Math.min(80, lines.length); i++) {
    const line = lines[i];
    if (!/^\s*(?:import\b|from\s+\S+\s+import\b)/.test(line)) continue;
    if (!objectiveTerms.some(term => line.toLowerCase().includes(term))) continue;
    found.push(`${i + 1}: ${line.slice(0, 400)}`);
    if (found.length >= 4) break;
  }
  const text = found.join("\n");
  return Buffer.byteLength(text) <= 1_500 ? text : "";
}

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
    description: "Read a small candidate file by relative path. For files over 8 KB, use source_search or source_excerpt. Returns exact SHA-256.",
    parameters: object({ path: string }),
    async execute(_id, args) {
      try {
        const path = await boundedPath(args.path);
        const bytes = await readFile(path);
        if (bytes.length > 8_000) {
          const sourceLines = bytes.toString("utf8").split("\n");
          const requested = [...request.prompt.matchAll(/\bAround line (\d+):/gi)]
            .map(match => Number(match[1])).filter(line => line >= 1 && line <= sourceLines.length);
          if (requested.length) {
            const first = Math.max(1, Math.min(...requested) - 15);
            const last = Math.min(sourceLines.length, Math.max(...requested) + 40);
            if (last - first < 120) {
              const numbered = sourceLines.slice(first - 1, last)
                .map((line, i) => `${first + i}: ${line}`).join("\n");
              if (Buffer.byteLength(numbered) <= 8_000) {
                return result(`${args.path} SHA-256 ${sha(bytes)}; ${bytes.length} bytes, lines ${first}-${last} of ${sourceLines.length} (excerpt from objective line, file truncated)\n${numbered}`);
              }
            }
          }
          return result(`${args.path} SHA-256 ${sha(bytes)}; ${bytes.length} bytes, ${sourceLines.length} lines. Use source_search for a literal or source_excerpt for a bounded line range.`);
        }
        const lines = bytes.toString("utf8").split("\n").map((line, i) => `${i + 1}: ${line}`).join("\n");
        return result(`${args.path} SHA-256 ${sha(bytes)}\n${lines}`);
      } catch (error) { return result(`Read rejected: ${error.message}`); }
    },
  },
  {
    name: "source_search", label: "Search candidate source", approval: "read", loadMode: "essential",
    description: "Find a literal in candidate files. Returns at most 40 matching path:line entries and each file's SHA-256 for source_edit; no shell.",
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
          const bytes = await readFile(path);
          const lines = bytes.toString("utf8").split("\n");
          let headed = false;
          for (let i = 0; i < lines.length && matches.length < 40; i++) {
            if (lines[i].includes(args.literal)) {
              if (!headed) { matches.push(`${next} SHA-256 ${sha(bytes)}`); headed = true; }
              matches.push(`${next}:${i + 1}: ${lines[i].slice(0, 240)}`);
            }
          }
        }
      }
      return result(matches.length ? matches.join("\n") : "No match in scanned candidate files.");
    },
  },
  {
    name: "source_excerpt", label: "Read bounded source lines", approval: "read", loadMode: "essential",
    description: "Read up to 120 numbered lines from one candidate file, with exact whole-file SHA-256 for source_edit.",
    parameters: object({ path: string, start_line: { type: "integer", minimum: 1 },
                         end_line: { type: "integer", minimum: 1 } }),
    async execute(_id, args) {
      try {
        const path = await boundedPath(args.path);
        const bytes = await readFile(path);
        if (bytes.length > 2_000_000) throw new Error("Source file exceeds 2 MB");
        if (!Number.isInteger(args.start_line) || !Number.isInteger(args.end_line) ||
            args.start_line < 1 || args.end_line < args.start_line ||
            args.end_line - args.start_line >= 120) throw new Error("Use a valid range of at most 120 lines");
        const lines = new TextDecoder("utf-8", { fatal: true }).decode(bytes).split("\n");
        if (args.start_line > lines.length) throw new Error("Start line exceeds file length");
        const end = Math.min(args.end_line, lines.length);
        const numbered = lines.slice(args.start_line - 1, end)
          .map((line, i) => `${args.start_line + i}: ${line}`).join("\n");
        if (Buffer.byteLength(numbered) > 12_000) {
          return result(`${args.path} SHA-256 ${sha(bytes)}; excerpt exceeds 12 KB. Request a narrower line range.`);
        }
        const imports = relatedImports(lines, args.start_line);
        const header = imports ? `Related imports from file header:\n${imports}\n` : "";
        return result(`${args.path} SHA-256 ${sha(bytes)}; lines ${args.start_line}-${end} of ${lines.length}\n${header}${numbered}`);
      } catch (error) { return result(`Excerpt rejected: ${error.message}`); }
    },
  },
  {
    name: "source_edit", label: "Edit candidate source", approval: "write", loadMode: "essential",
    description: "Replace one exact, unique substring in an allowed file. Requires the whole-file SHA-256 returned by source_read, source_search or source_excerpt.",
    parameters: object({ path: string, version: string, find: { type: "string", minLength: 1 }, replace: string }),
    async execute(_id, args) {
      try {
        const path = await boundedPath(args.path, true);
        const bytes = await readFile(path);
        const sourceMode = (await lstat(path)).mode & 0o777;
        if (bytes.length > 2_000_000) throw new Error("Source file exceeds 2 MB");
        if (sha(bytes) !== args.version) throw new Error("Source version changed; reread it");
        const before = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
        const first = before.indexOf(args.find);
        if (first < 0 || before.indexOf(args.find, first + 1) >= 0) throw new Error("Find text must occur exactly once");
        const after = before.slice(0, first) + args.replace + before.slice(first + args.find.length);
        if (Buffer.byteLength(after) > 2_000_000) throw new Error("Edited file exceeds 2 MB");
        const staged = `${path}.stratum-${process.pid}.tmp`;
        try {
          await writeFile(staged, after, { flag: "wx", mode: sourceMode });
          await rename(staged, path);
        } catch (error) {
          await unlink(staged).catch(() => {});
          throw error;
        }
        return result(`Edited ${args.path}; new SHA-256 ${sha(after)}`);
      } catch (error) { return result(`Edit rejected: ${error.message}`); }
    },
  },
  {
    name: "source_edit_batch", label: "Apply exact source replacements", approval: "write", loadMode: "essential",
    description: "Atomically apply 1-20 exact replacements in one allowed file. Each edit states the required occurrence count, so repeated identifiers can be replaced safely. Requires whole-file SHA-256.",
    parameters: object({
      path: string, version: string,
      edits: { type: "array", minItems: 1, maxItems: 20,
               items: object({ find: { type: "string", minLength: 1 },
                               replace: string, count: { type: "integer", minimum: 1, maximum: 100 } }) },
    }),
    async execute(_id, args) {
      try {
        const path = await boundedPath(args.path, true);
        const bytes = await readFile(path);
        const sourceMode = (await lstat(path)).mode & 0o777;
        if (bytes.length > 2_000_000) throw new Error("Source file exceeds 2 MB");
        if (sha(bytes) !== args.version) throw new Error("Source version changed; reread it");
        if (!Array.isArray(args.edits) || args.edits.length < 1 || args.edits.length > 20) {
          throw new Error("Supply 1-20 replacements");
        }
        let after = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
        for (const edit of args.edits) {
          if (!edit || typeof edit.find !== "string" || !edit.find ||
              typeof edit.replace !== "string" || !Number.isInteger(edit.count) ||
              edit.count < 1 || edit.count > 100 || edit.find === edit.replace) {
            throw new Error("Invalid replacement");
          }
          const actual = after.split(edit.find).length - 1;
          if (actual !== edit.count) throw new Error(`Expected ${edit.count} occurrences; found ${actual}`);
          after = after.split(edit.find).join(edit.replace);
          if (Buffer.byteLength(after) > 2_000_000) throw new Error("Edited file exceeds 2 MB");
        }
        const staged = `${path}.stratum-${process.pid}.tmp`;
        try {
          await writeFile(staged, after, { flag: "wx", mode: sourceMode });
          await rename(staged, path);
        } catch (error) {
          await unlink(staged).catch(() => {});
          throw error;
        }
        return result(`Applied ${args.edits.length} replacements to ${args.path}; new SHA-256 ${sha(after)}`);
      } catch (error) { return result(`Batch edit rejected: ${error.message}`); }
    },
  },
  {
    name: "source_remove_duplicate", label: "Remove adjacent duplicate block", approval: "write", loadMode: "essential",
    description: "Delete the second of two adjacent identical blocks that start with the same unique literal line, including up to two blank spacer lines. Refuses ambiguous or unequal blocks. Requires the whole-file SHA-256, supplied in the initial prompt or by source_search/source_excerpt.",
    parameters: object({ path: string, version: string,
                         literal: { type: "string", minLength: 1, maxLength: 200 } }),
    async execute(_id, args) {
      try {
        const path = await boundedPath(args.path, true);
        const bytes = await readFile(path);
        const sourceMode = (await lstat(path)).mode & 0o777;
        if (bytes.length > 2_000_000) throw new Error("Source file exceeds 2 MB");
        if (sha(bytes) !== args.version) throw new Error("Source version changed; reread it");
        const source = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
        const edit = removeAdjacentDuplicate(source, args.literal);
        const staged = `${path}.stratum-${process.pid}.tmp`;
        try {
          await writeFile(staged, edit.after, { flag: "wx", mode: sourceMode });
          await rename(staged, path);
        } catch (error) {
          await unlink(staged).catch(() => {});
          throw error;
        }
        return result(`Removed duplicate beginning at line ${edit.duplicate_line} of ${args.path}; ${edit.removed_lines} lines removed; new SHA-256 ${sha(edit.after)}`);
      } catch (error) { return result(`Duplicate removal rejected: ${error.message}`); }
    },
  },
];
const slash = request.model.indexOf("/");
if (slash <= 0) throw new Error("model must be provider/model");
const authStorage = await discoverAuthStorage();
// Load settings from the parent-owned run directory, never candidate files.
const settings = await Settings.init({ cwd: process.cwd() });
const registry = new ModelRegistry(authStorage);
await registry.refresh();
const model = registry.find(request.model.slice(0, slash), request.model.slice(slash + 1));
if (!model) throw new Error(`OMP model ${request.model} is unavailable`);
const duplicateBlockTask = /\b(duplicate|copy-paste|twice in a row|copied twice)\b/i.test(request.prompt) &&
  /\b(block|second copy|identical)\b/i.test(request.prompt);
const exactSnippetTask = !duplicateBlockTask && request.writable.length === 1 &&
  /\breplace this\b/i.test(request.prompt) && request.prompt.includes("```") &&
  !/\b(move|swap|dedent|wrap)\b/i.test(request.prompt) &&
  !/\\u[0-9a-fA-F]{4}/.test(request.prompt);
let directExactEditTask = false;
if (exactSnippetTask) {
  try { directExactEditTask = (await readFile(await boundedPath(request.writable[0]))).length <= 8_000; }
  catch { /* Fall back to the existing guarded source tools. */ }
}
const activeTools = duplicateBlockTask ? tools : tools.filter(tool => tool.name !== "source_remove_duplicate");
async function initialVersions() {
  if (!duplicateBlockTask && !directExactEditTask) return "";
  const items = [];
  for (const relative of request.writable.slice(0, 10)) {
    try {
      const bytes = await readFile(await boundedPath(relative));
      if (bytes.length <= 2_000_000) items.push(`${relative} SHA-256 ${sha(bytes)}`);
    } catch { /* Candidate path can be missing; the model may still search. */ }
  }
  return items.join("\n");
}
const versionEvidence = await initialVersions();
const instruction = duplicateBlockTask
  ? `You are a coding assistant. Candidate files you may edit: ${request.writable.join(", ")}. The user prompt includes current whole-file SHA-256 hashes for candidate writable files. If the objective names the starting line of two adjacent identical blocks, use source_remove_duplicate({path,version,literal}) directly with that hash; the tool checks uniqueness and equality locally. If it rejects or the literal is unclear, search for named symbols or use source_excerpt({path,start_line,end_line}) near a given line. Those return the whole-file SHA-256. Otherwise use source_edit({path,version,find,replace}) for one unique occurrence or source_edit_batch({path,version,edits:[{find,replace,count}]}) for repeated text or several exact replacements in one file. source_read({path}) shows complete small files only. Make the smallest complete change, then finish briefly. No shell or test runner is available; the parent verifies separately.`
  : directExactEditTask
  ? `You are a coding assistant. Candidate files you may edit: ${request.writable.join(", ")}. The user prompt includes current whole-file SHA-256 hashes for candidate writable files. When the user supplies exact old and new text, apply it directly with source_edit({path,version,find,replace}) for one unique occurrence or source_edit_batch({path,version,edits:[{find,replace,count}]}) for several replacements or known repeated occurrences. Use the given hash as version. If an edit is rejected or the old text is incomplete, inspect source_read, source_search or source_excerpt first. Make every requested change exactly and finish briefly. No shell or test runner is available; the parent verifies separately.`
  : `You are a coding assistant. Candidate files you may edit: ${request.writable.join(", ")}. Search for named symbols or use source_excerpt({path,start_line,end_line}) near a given line. Both return the whole-file SHA-256; excerpts of large files may also show related imports from their header. Prefer an existing helper when it satisfies the requested behavior. Use source_edit({path,version,find,replace}) for one unique occurrence or source_edit_batch({path,version,edits:[{find,replace,count}]}) for repeated text or several exact replacements in one file. source_read({path}) shows complete small files only. Make the smallest complete change, then finish briefly. No shell or test runner is available; the parent verifies separately.`;
const { session } = await createAgentSession({
  cwd: root, authStorage, modelRegistry: registry, settings, model, thinkingLevel: "low",
  systemPrompt: [instruction],
  customTools: activeTools, toolNames: activeTools.map(tool => tool.name),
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
try { await session.prompt(versionEvidence ? `${request.prompt}\n\nCandidate file versions (hashes only):\n${versionEvidence}` : request.prompt); }
finally { unsubscribe(); await session.dispose(); }
