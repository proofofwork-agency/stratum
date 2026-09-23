// Shared process boundary. The model cannot supply commands, database paths,
// interpreter names, refresh bypasses, or scopes outside operator configuration.
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const project = resolve(dirname(fileURLToPath(import.meta.url)), "..");

export function configuration(env = process.env) {
  const scopes = (env.STRATUM_SCOPES || "").split(",").map(s => s.trim()).filter(Boolean);
  if (!scopes.length) throw new Error("Set STRATUM_SCOPES to previously indexed scope names.");
  const python = env.STRATUM_PYTHON || resolve(project, ".venv/bin/python");
  if (!existsSync(python)) throw new Error("Install Stratum's .venv or set STRATUM_PYTHON to an absolute interpreter path.");
  if (!env.STRATUM_DB) throw new Error("Set STRATUM_DB to the evidence database path.");
  const budget = Number(env.STRATUM_MAX_BUDGET || 8000);
  if (!Number.isSafeInteger(budget) || budget < 100 || budget > 100000) throw new Error("Invalid STRATUM_MAX_BUDGET.");
  return { python, db: resolve(env.STRATUM_DB), scopes, budget, meter: env.STRATUM_METER || "utf8_bytes", semantic: env.STRATUM_SEMANTIC === "1" };
}

export function invoke(action, params, signal, config = configuration()) {
  const budget = params.budget ?? config.budget;
  if (!Number.isSafeInteger(budget) || budget < 1 || budget > config.budget) {
    return Promise.reject(new Error(`Budget must be 1..${config.budget} ${config.meter} units.`));
  }
  const argv = ["-m", "stratum", "--db", config.db, "--meter", config.meter];
  if (config.semantic && action === "research") argv.push("--semantic");
  if (action === "research") {
    if (typeof params.query !== "string" || !params.query.trim() || params.query.length > 16000) {
      return Promise.reject(new Error("A nonempty query of at most 16000 characters is required."));
    }
    // -- ends option parsing for the model-controlled positional query.
    argv.push("research", "--request-only", "--budget", String(budget));
    for (const scope of config.scopes) argv.push("--scope", scope);
    argv.push("--", params.query);
  } else if (action === "expand") {
    if (typeof params.ref !== "string" || !/^[a-f0-9]{64}$/.test(params.ref)) {
      return Promise.reject(new Error("An exact evidence reference is required."));
    }
    argv.push("expand", "--budget", String(budget));
    for (const scope of config.scopes) argv.push("--scope", scope);
    for (const key of ["start", "end"]) {
      if (params[key] !== undefined) {
        if (!Number.isSafeInteger(params[key]) || params[key] < 1) return Promise.reject(new Error("Lines must be positive integers."));
        argv.push(`--${key}`, String(params[key]));
      }
    }
    argv.push(params.ref);
  } else if (action === "locate" || action === "prefetch" || action === "discover" || action === "bundle") {
    if (typeof params.scope !== "string" || !config.scopes.includes(params.scope)) {
      return Promise.reject(new Error("Scope must be one of the configured scopes."));
    }
    if (action !== "discover" && (typeof params.path !== "string" || !params.path || params.path.length > 1000 || params.path.startsWith("/") || params.path.split("/").some(s => s === "." || s === ".."))) {
      return Promise.reject(new Error("Path must be relative to the indexed scope."));
    }
    if (action === "locate") {
      if (typeof params.literal !== "string" || !params.literal || params.literal.length > 1000) {
        return Promise.reject(new Error("A literal of 1..1000 characters is required."));
      }
      argv.push("locate", "--budget", String(budget), "--", params.scope, params.path, params.literal);
    } else if (action === "prefetch") {
      if (typeof params.query !== "string" || !params.query.trim() || params.query.length > 16000) {
        return Promise.reject(new Error("A bounded nonempty query is required."));
      }
      argv.push("prefetch", "--budget", String(budget), "--", params.scope, params.path, params.query);
    } else if (action === "discover") {
      if (typeof params.query !== "string" || !params.query.trim() || params.query.length > 16000) {
        return Promise.reject(new Error("A bounded nonempty query is required."));
      }
      argv.push("discover", "--", params.scope, params.query);
    } else {
      argv.push("bundle", "--budget", String(budget), "--", params.scope, params.path);
    }
  } else {
    return Promise.reject(new Error("Unknown Stratum operation."));
  }
  if (signal?.aborted) return Promise.reject(new Error("Stratum operation aborted."));
  return new Promise((accept, reject) => {
    const child = spawn(config.python, argv, { cwd: project, stdio: ["ignore", "pipe", "pipe"], detached: process.platform !== "win32" });
    let stdout = [], stderr = [], size = 0, failure;
    const stop = reason => {
      failure ||= new Error(reason);
      try {
        if (process.platform !== "win32" && child.pid) process.kill(-child.pid, "SIGKILL");
        else child.kill("SIGKILL");
      } catch (err) { if (err.code !== "ESRCH") failure = err; }
    };
    const abort = () => stop("Stratum operation aborted.");
    const timer = setTimeout(() => stop("Stratum operation exceeded 120 seconds; index the corpus separately first."), 120000);
    signal?.addEventListener("abort", abort, { once: true });
    if (signal?.aborted) abort();
    const collect = dest => data => {
      size += data.length;
      if (size > 2000000) stop("Stratum process output exceeded 2 MB.");
      else dest.push(data);
    };
    child.stdout.on("data", collect(stdout));
    child.stderr.on("data", collect(stderr));
    child.on("error", err => { failure = err; });
    child.on("close", code => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", abort);
      if (failure) return reject(failure);
      if (code !== 0) return reject(new Error(Buffer.concat(stderr).toString("utf8").slice(0, 2000) || `Stratum exited ${code}`));
      try {
        const value = JSON.parse(Buffer.concat(stdout).toString("utf8"));
        accept({ content: [{ type: "text", text: JSON.stringify(value) }], details: { meter: config.meter, budget } });
      } catch { reject(new Error("Stratum returned invalid JSON.")); }
    });
  });
}
