// RTK v0.49.0 OMP benchmark adapter. No global hook/config installation.
// Delegates command selection to RTK's own `rewrite` CLI and keeps OMP's
// approval gate in charge of the command that actually executes.
import { createHash } from "node:crypto";
import { appendFileSync } from "node:fs";
import { delimiter, dirname } from "node:path";
import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";

export const RTK_VERSION = "0.49.0";
export const RTK_BIN = "/Users/danillofelanso/projects/proofofworks/ds/.bench/tools/rtk/v0.49.0/rtk";
const DEFAULT_AUDIT = "/Users/danillofelanso/projects/proofofworks/ds/.bench/tools/rtk/omp-adapter-audit.jsonl";
const TIMEOUT_MS = 2_000;

function hash(value: string): string {
  return createHash("sha256").update(value).digest("hex");
}

export type RewriteDecision = {
  status: "rewritten" | "passthrough" | "failed";
  command: string;
  rtkCode: number | null;
  reason: string;
};

// Pure decision helper for offline tests; `invoke` runs only the pinned RTK CLI.
export async function decideRewrite(
  command: string,
  invoke: (command: string) => Promise<{ code: number; stdout: string; killed?: boolean }>,
): Promise<RewriteDecision> {
  if (!command.trim()) return { status: "passthrough", command, rtkCode: null, reason: "empty" };
  if (/^\s*(?:rtk\s|['"]?\/[^\s'";]+\/rtk['"]?\s)/.test(command)) {
    return { status: "passthrough", command, rtkCode: null, reason: "already-rtk" };
  }
  try {
    const result = await invoke(command);
    if (result.killed) return { status: "failed", command, rtkCode: result.code, reason: "timeout-or-abort" };
    const rewritten = result.stdout.trim();
    if ((result.code === 0 || result.code === 3) && rewritten && rewritten !== command) {
      return { status: "rewritten", command: rewritten, rtkCode: result.code, reason: "rtk-rewrite" };
    }
    if (result.code === 1 || result.code === 2 || rewritten === command) {
      return { status: "passthrough", command, rtkCode: result.code, reason: result.code === 2 ? "rtk-deny-defer-to-omp" : "no-rule" };
    }
    return { status: "failed", command, rtkCode: result.code, reason: "unexpected-rtk-result" };
  } catch {
    return { status: "failed", command, rtkCode: null, reason: "rtk-exec-error" };
  }
}

export default function (pi: ExtensionAPI) {
  let auditWarned = false;
  const auditPath = process.env.STRATUM_RTK_AUDIT || DEFAULT_AUDIT;
  // Comparator OMP is an isolated child process. Expose only this pinned
  // binary to its shell tools; no user/global PATH or config file is edited.
  const rtkDir = dirname(RTK_BIN);
  const pathParts = (process.env.PATH || "").split(delimiter);
  if (pathParts[0] !== rtkDir) process.env.PATH = [rtkDir, ...pathParts.filter(part => part !== rtkDir)].join(delimiter);
  pi.on("tool_call", async (event, ctx) => {
    if (event.toolName !== "bash") return;
    const original = event.input.command;
    if (typeof original !== "string") return;
    const started = performance.now();
    const decision = await decideRewrite(original, async command => {
      const result = await pi.exec(RTK_BIN, ["rewrite", command], { timeout: TIMEOUT_MS, signal: ctx.signal });
      return { code: result.code, stdout: result.stdout, killed: result.killed };
    });
    try {
      appendFileSync(auditPath, JSON.stringify({
        at: new Date().toISOString(), toolCallId: event.toolCallId,
        status: decision.status, reason: decision.reason, rtkCode: decision.rtkCode,
        originalSha256: hash(original), originalChars: original.length,
        executedSha256: hash(decision.command), executedChars: decision.command.length,
        rewriteMs: Math.round((performance.now() - started) * 1000) / 1000,
      }) + "\n", { mode: 0o600 });
    } catch (error) {
      if (!auditWarned) {
        console.warn(`[stratum-rtk] audit unavailable: ${String(error)}`);
        auditWarned = true;
      }
    }
    if (decision.status === "failed") console.warn(`[stratum-rtk] rewrite failed: ${decision.reason}`);
    if (decision.status === "rewritten") {
      // Current OMP requires an input revision; mutating event.input (as the
      // upstream Pi extension does) is not applied to model-issued tool calls.
      return { input: { ...event.input, command: decision.command } };
    }
  });
}
