// Real native extension loaders + real Python subprocess; no model/provider call.
// Run: node smoke.mjs pi | bun smoke.mjs omp /absolute/path/to/installed/package [prefetch]
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync, rmSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { configuration, invoke } from "./bridge.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const mode = process.argv[2];
if (!["pi", "omp"].includes(mode)) throw new Error("Pass pi or omp [installed OMP package path]");
const root = mkdtempSync(resolve(tmpdir(), "stratum-native-"));
try {
  process.env.STRATUM_DB = resolve(root, "evidence.sqlite");
  process.env.STRATUM_SCOPES = "smoke";
  process.env.STRATUM_MAX_BUDGET = "4000";
  process.env.STRATUM_METER = "utf8_bytes";
  process.env.STRATUM_SEMANTIC = "0";
  const python = resolve(here, "../.venv/bin/python");
  process.env.STRATUM_PYTHON = python;
  writeFileSync(resolve(root, "example.py"), "def amber_token(value):\n    return value == 'accepted'\n");
  execFileSync(python, ["-m", "stratum", "--db", process.env.STRATUM_DB, "index", "smoke", root], { cwd: resolve(here, "..") });
  const pkg = mode === "pi" ? resolve(here, "node_modules/@earendil-works/pi-coding-agent") : resolve(process.argv[3]);
  const loaderPath = mode === "pi" ? "dist/core/extensions/loader.js" : "src/extensibility/extensions/loader.ts";
  const { loadExtensions } = await import(pathToFileURL(resolve(pkg, loaderPath)).href);
  const variant = mode === "omp" && process.argv[4] === "prefetch" ? "omp-prefetch" : mode;
  const loaded = await loadExtensions([resolve(here, `${variant}.ts`)], root);
  assert.deepEqual(loaded.errors, []);
  assert.equal(loaded.extensions.length, 1);
  const tools = loaded.extensions[0].tools;
  const call = (name, params, signal) => {
    const definition = tools.get(name).definition;
    // Schemas differ (Pi TypeBox, OMP injected Zod); both must have fields.
    assert.ok(definition.parameters);
    return mode === "pi"
      ? definition.execute("smoke-call", params, signal, undefined, {})
      : definition.execute("smoke-call", params, signal, undefined, {});
  };
  const result = await call("stratum_research", { query: "amber_token", budget: 3500 });
  assert.ok(Buffer.byteLength(result.content[0].text) <= 3500);
  const request = JSON.parse(result.content[0].text);
  assert.ok(request.evidence.some(e => e.text.includes("accepted")));
  const ref = request.evidence[0].ref;
  const expanded = await call("stratum_expand", { ref });
  assert.match(JSON.parse(expanded.content[0].text).text, /amber_token/);
  if (mode === "omp") {
    const found = await call("stratum_locate", { scope: "smoke", path: "example.py", literal: "accepted" });
    assert.equal(JSON.parse(found.content[0].text).matches, 1);
    await assert.rejects(call("stratum_locate", { scope: "different-scope", path: "example.py", literal: "accepted" }), /Scope/);
    await assert.rejects(call("stratum_locate", { scope: "smoke", path: "../example.py", literal: "accepted" }), /Path/);
  }
  await assert.rejects(call("stratum_research", { query: "amber_token", budget: 4001 }), /Budget/);
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(call("stratum_research", { query: "amber_token" }, controller.signal), /aborted/);
  const running = new AbortController();
  const interrupted = call("stratum_research", { query: "amber_token" }, running.signal);
  setTimeout(() => running.abort(), 1);
  await assert.rejects(interrupted, /aborted/);
  const restricted = { ...configuration(), scopes: ["different-scope"] };
  await assert.rejects(invoke("expand", { ref }, undefined, restricted), /outside configured scopes/);
  writeFileSync(resolve(root, "example.py"), "def amber_token(value):\n    return value == 'changed'\n");
  await assert.rejects(call("stratum_expand", { ref }), /stale/);
  if (mode === "omp") {
    await assert.rejects(call("stratum_locate", { scope: "smoke", path: "example.py", literal: "changed" }), /changed/);
  }
  const fresh = await call("stratum_research", { query: "amber_token" });
  assert.match(fresh.content[0].text, /changed/);
  console.log(JSON.stringify({ harness: variant, version: JSON.parse(readFileSync(resolve(pkg, "package.json"))).version,
    native_loader: "passed", real_subprocess: "passed", freshness: "passed", scope_boundary: "passed",
    budget: "passed", cancellation: "passed", provider_calls: 0 }));
} finally {
  // Only the unique test-owned temp directory is removed.
  rmSync(root, { recursive: true, force: true });
}
