// Native OMP extension tool measurement. No model/provider calls or answer-quality claims.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { resolve, dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const pkg = resolve(process.argv[2] ?? "");
const cases = [
  { id: "coding-boundary", query: "verification_boundary docker_oracle_v1 trusted verifier", path: "coding.py", needle: "verification_boundary" },
  { id: "fix-preflight", query: "docker mount preflight pull never read only", path: "oracle/fix.py", needle: "--pull=never" },
  { id: "compiler-witness", query: "witness_cap research budget", path: "compiler.py", needle: "witness_cap" },
  { id: "cli-catalog", query: "stratum fix catalog required Docker verifier", path: "cli.py", needle: "--catalog" },
];
const root = mkdtempSync(join(tmpdir(), "stratum-omp-bench-"));
const python = resolve(repo, ".venv/bin/python");
const env = { ...process.env, STRATUM_DB: join(root, "evidence.sqlite"), STRATUM_SCOPES: "stratum-bench", STRATUM_MAX_BUDGET: "4000", STRATUM_METER: "utf8_bytes", STRATUM_SEMANTIC: "0", STRATUM_PYTHON: python };
const now = () => performance.now();
try {
  const indexStart = now();
  execFileSync(python, ["-m", "stratum", "--db", env.STRATUM_DB, "index", "stratum-bench", resolve(repo, "stratum")], { cwd: repo, env });
  const indexMs = now() - indexStart;
  Object.assign(process.env, env);
  const { loadExtensions } = await import(pathToFileURL(resolve(pkg, "src/extensibility/extensions/loader.ts")).href);
  const loaded = await loadExtensions([resolve(repo, "integrations/omp.ts")], root);
  if (loaded.errors.length || loaded.extensions.length !== 1) throw new Error(`OMP loader: ${JSON.stringify(loaded.errors)}`);
  const tool = loaded.extensions[0].tools.get("stratum_research").definition;
  const rows = [];
  for (const item of cases) {
    const file = resolve(repo, "stratum", item.path);
    const readStart = now();
    const content = readFileSync(file, "utf8");
    const fullFileMs = now() - readStart;
    if (!content.includes(item.needle)) throw new Error(`Frozen needle absent: ${item.id}`);
    const toolStart = now();
    const answer = await tool.execute(item.id, { query: item.query, budget: 4000 }, undefined, {}, undefined);
    const toolMs = now() - toolStart;
    const packet = JSON.parse(answer.content[0].text);
    const hit = packet.evidence?.some(e => e.path?.endsWith(item.path) && e.text?.includes(item.needle)) ?? false;
    rows.push({ id: item.id, hit, full_file_bytes: Buffer.byteLength(content), plugin_bytes: Buffer.byteLength(answer.content[0].text), full_file_read_ms: +fullFileMs.toFixed(3), plugin_call_ms: +toolMs.toFixed(3) });
  }
  const fileBytes = rows.reduce((n, r) => n + r.full_file_bytes, 0);
  const pluginBytes = rows.reduce((n, r) => n + r.plugin_bytes, 0);
  console.log(JSON.stringify({ schema: 1, kind: "native_omp_tool_only_no_model", omp_version: JSON.parse(readFileSync(resolve(pkg, "package.json"))).version, frozen_cases: cases, index_ms: +indexMs.toFixed(3), rows, summary: { hits: rows.filter(r => r.hit).length, total: rows.length, full_file_bytes: fileBytes, plugin_bytes: pluginBytes, byte_reduction_vs_oracle_full_file: +(1 - pluginBytes / fileBytes).toFixed(4), plugin_call_ms: +rows.reduce((n, r) => n + r.plugin_call_ms, 0).toFixed(3) }, limits: ["The comparator knows the correct file and reads its whole content; OMP can select smaller excerpts.", "No model answered tasks, so this does not establish correctness, billed token, cost, or end-to-end gain.", "Index setup time is separate and must be amortized across use."] }, null, 2));
} finally {
  rmSync(root, { recursive: true, force: true });
}
