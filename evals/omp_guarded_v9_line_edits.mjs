// Experimental OMP SDK coding agent with only root-bound, audited file tools.
// It cannot invoke the shell, MCP, extensions, or built-in file tools.
import { createHash } from "node:crypto";
import { existsSync, realpathSync } from "node:fs";
import { lstat, readFile, readdir, rename, unlink, writeFile } from "node:fs/promises";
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
    description: "Read a small candidate file by relative path. For files over 8 KB, use source_search or source_excerpt. Returns exact SHA-256.",
    parameters: object({ path: string }),
    async execute(_id, args) {
      try {
        const path = await boundedPath(args.path);
        const bytes = await readFile(path);
        if (bytes.length > 8_000) {
          const count = bytes.toString("utf8").split("\n").length;
          return result(`${args.path} SHA-256 ${sha(bytes)}; ${bytes.length} bytes, ${count} lines. Use source_search for a literal or source_excerpt for a bounded line range.`);
        }
        const lines = bytes.toString("utf8").split("\n").map((line, i) => `${i + 1}: ${line}`).join("\n");
        return result(`${args.path} SHA-256 ${sha(bytes)}\n${lines}`);
      } catch (error) { return result(`Read rejected: ${error.message}`); }
    },
  },
  {
    name: "source_search", label: "Search candidate source", approval: "read", loadMode: "essential",
    description: "Find a literal in candidate files. Returns each file's SHA-256 and up to four hits with nearby source lines for direct editing; remaining hits are listed by line. No shell.",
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
          const hits = [];
          for (let i = 0; i < lines.length && hits.length < 40; i++) {
            if (lines[i].includes(args.literal)) hits.push(i);
          }
          if (!hits.length) continue;
          matches.push(`${next} SHA-256 ${sha(bytes)}; ${lines.length} lines; ${hits.length}${hits.length === 40 ? "+" : ""} hits`);
          const shown = new Set();
          for (const hit of hits.slice(0, 4)) {
            for (let i = Math.max(0, hit - 3); i <= Math.min(lines.length - 1, hit + 3); i++) {
              if (shown.has(i)) continue;
              shown.add(i);
              matches.push(`${next}:${i + 1}: ${lines[i].slice(0, 240)}`);
            }
          }
          for (const hit of hits.slice(4)) {
            if (shown.has(hit)) continue;
            matches.push(`${next}:${hit + 1}: ${lines[hit].slice(0, 240)}`);
          }
          if (Buffer.byteLength(matches.join("\n")) > 12_000) break;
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
        return result(`${args.path} SHA-256 ${sha(bytes)}; lines ${args.start_line}-${end} of ${lines.length}\n${numbered}`);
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
    name: "source_edit_lines", label: "Replace numbered source lines", approval: "write", loadMode: "essential",
    description: "Atomically replace 1-20 non-overlapping numbered line ranges in one allowed UTF-8 file. All ranges refer to the same original file version returned by source_search or source_excerpt. Include exact replacement text, without a trailing newline; empty text deletes a range.",
    parameters: object({
      path: string, version: string,
      edits: { type: "array", minItems: 1, maxItems: 20,
               items: object({ start_line: { type: "integer", minimum: 1 },
                               end_line: { type: "integer", minimum: 1 }, replace: string }) },
    }),
    async execute(_id, args) {
      try {
        const path = await boundedPath(args.path, true);
        const bytes = await readFile(path);
        const sourceMode = (await lstat(path)).mode & 0o777;
        if (bytes.length > 2_000_000) throw new Error("Source file exceeds 2 MB");
        if (sha(bytes) !== args.version) throw new Error("Source version changed; reread it");
        if (!Array.isArray(args.edits) || args.edits.length < 1 || args.edits.length > 20) {
          throw new Error("Supply 1-20 line replacements");
        }
        const lines = new TextDecoder("utf-8", { fatal: true }).decode(bytes).split("\n");
        const edits = [...args.edits].sort((a, b) => b.start_line - a.start_line);
        let previousStart = lines.length + 1;
        for (const edit of edits) {
          if (!edit || !Number.isInteger(edit.start_line) || !Number.isInteger(edit.end_line) ||
              edit.start_line < 1 || edit.end_line < edit.start_line ||
              edit.end_line - edit.start_line >= 120 || edit.end_line >= previousStart ||
              edit.end_line > lines.length || typeof edit.replace !== "string" ||
              edit.replace.endsWith("\n") || edit.replace.includes("\r")) {
            throw new Error("Invalid or overlapping line replacement");
          }
          previousStart = edit.start_line;
        }
        for (const edit of edits) {
          lines.splice(edit.start_line - 1, edit.end_line - edit.start_line + 1,
                       ...(edit.replace ? edit.replace.split("\n") : []));
        }
        const after = lines.join("\n");
        if (Buffer.byteLength(after) > 2_000_000) throw new Error("Edited file exceeds 2 MB");
        const staged = `${path}.stratum-${process.pid}.tmp`;
        try {
          await writeFile(staged, after, { flag: "wx", mode: sourceMode });
          await rename(staged, path);
        } catch (error) {
          await unlink(staged).catch(() => {});
          throw error;
        }
        return result(`Applied ${edits.length} line replacements to ${args.path}; new SHA-256 ${sha(after)}`);
      } catch (error) { return result(`Line edit rejected: ${error.message}`); }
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
const { session } = await createAgentSession({
  cwd: root, authStorage, modelRegistry: registry, settings, model, thinkingLevel: "low",
  systemPrompt: [`You are a coding assistant. Candidate files you may edit: ${request.writable.join(", ")}. Search for named symbols or use source_excerpt({path,start_line,end_line}) near a given line. Both return the whole-file SHA-256. Use source_edit_lines({path,version,edits:[{start_line,end_line,replace}]}) to replace numbered ranges, especially for exact blocks or multiple changes in one file; all ranges use the original line numbers. For text replacements use source_edit({path,version,find,replace}) or source_edit_batch({path,version,edits:[{find,replace,count}]}). source_read({path}) shows complete small files only. When the user specifies an exact final code block, include nearby blank lines in the replacement if needed so the resulting lines match that block exactly. Make the smallest complete change, then finish briefly. No shell or test runner is available; the parent verifies separately.`],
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
