import { afterEach, beforeEach, expect, test } from "bun:test";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import stratumContext, { VERSION } from "../index";

const prior = { ...process.env };
let root = "";

beforeEach(() => {
	for (const key of Object.keys(process.env)) if (key.startsWith("STRATUM_CTX")) delete process.env[key];
	root = mkdtempSync(join(tmpdir(), "stratum-session-"));
	writeFileSync(join(root, "package.json"), JSON.stringify({ scripts: { test: "bun test" } }));
	mkdirSync(join(root, "src"));
	writeFileSync(join(root, "src", "a.ts"), "export const a = 1;\n");
});

afterEach(() => {
	for (const key of Object.keys(process.env)) if (!(key in prior)) delete process.env[key];
	for (const [key, value] of Object.entries(prior)) process.env[key] = value;
	rmSync(root, { recursive: true, force: true });
});

type Handler = (event: any, ctx: any) => any;
function load(): Map<string, Handler[]> {
	const handlers = new Map<string, Handler[]>();
	stratumContext({ on: (name: string, callback: Handler) => handlers.set(name, [...(handlers.get(name) ?? []), callback]) } as any);
	return handlers;
}
const first = (handlers: Map<string, Handler[]>, name: string, event: any, ctx: any) =>
	(handlers.get(name) ?? []).map(h => h(event, ctx)).find(r => r !== undefined);
const telemetry = (dir: string) => readFileSync(join(dir, "telemetry.jsonl"), "utf8").trim().split("\n").map(line => JSON.parse(line));

test("with no environment, the 1.0 defaults are active", () => {
	const handlers = load();
	for (const name of ["before_agent_start", "context", "before_provider_request", "tool_result"]) expect(handlers.has(name)).toBe(true);
	const ctx = { cwd: root, model: { provider: "zai", id: "glm-5.3-flash" }, sessionManager: { getArtifactsDir: () => join(root, "art"), getSessionId: () => "s1" } };
	const result = first(handlers, "before_agent_start", { prompt: "Fix a", systemPrompt: ["base"] }, ctx);
	expect(result.message.content).toContain("[stratum repo card");
	expect(result.systemPrompt).toHaveLength(2);
	const start = telemetry(join(root, "art", "stratum-ctx")).find(row => row.kind === "start");
	expect(start).toMatchObject({ version: VERSION, session: "s1", slim: true, card: true, specHits: true, briefing: false, tailGuard: "off", warnings: [] });
});

test("STRATUM_CTX=off registers nothing", () => {
	process.env.STRATUM_CTX = "off";
	expect(load().size).toBe(0);
});

test("state is per session: a switch starts fresh, re-injects the card and keeps telemetry apart", () => {
	const handlers = load();
	let sid = "A";
	const ctx = { cwd: root, model: { provider: "zai", id: "glm-5.3-flash" },
		sessionManager: { getArtifactsDir: () => join(root, `art-${sid}`), getSessionId: () => sid } };
	expect(first(handlers, "before_agent_start", { prompt: "task one" }, ctx)?.message?.content).toContain("repo card");
	expect(first(handlers, "before_agent_start", { prompt: "task two" }, ctx)?.message).toBeUndefined();
	sid = "B";
	expect(first(handlers, "before_agent_start", { prompt: "task three" }, ctx)?.message?.content).toContain("repo card");
	const a = telemetry(join(root, "art-A", "stratum-ctx")).filter(row => row.kind === "start");
	const b = telemetry(join(root, "art-B", "stratum-ctx")).filter(row => row.kind === "start");
	expect(a.map(row => row.session)).toEqual(["A"]);
	expect(b).toEqual([expect.objectContaining({ session: "B", previousSession: "A" })]);
});

test("a session's decisions are restored when it resumes, and do not leak into another session", () => {
	process.env.STRATUM_CTX_CONFIG = JSON.stringify({ protectRecentAssistant: 1, minResultChars: 10, checkpointMinTokens: 1, checkpointMinFraction: 0, horizonFactor: 100 });
	const archiveDir = join(root, "archive");
	process.env.STRATUM_CTX_ARCHIVE_DIR = archiveDir;
	let sid = "A";
	const ctx = { cwd: root, model: { provider: "zai", id: "glm-5.3-flash" }, sessionManager: { getSessionId: () => sid } };
	const messages = [
		{ role: "user", content: "first issue" },
		{ role: "assistant", content: [{ type: "toolCall", id: "c1", name: "bash", arguments: { command: "echo first" } }] },
		{ role: "toolResult", toolCallId: "c1", content: [{ type: "text", text: "x".repeat(8000) }] },
		{ role: "assistant", content: [{ type: "text", text: "done" }] },
		{ role: "user", content: "second issue" },
	];
	const stubbed = (out: any) => JSON.stringify(out.messages).includes("[stratum:");
	const handlers = load();
	expect(stubbed(first(handlers, "context", { messages }, ctx))).toBe(true);
	expect(existsSync(join(archiveDir, "state-A.json"))).toBe(true);
	sid = "B";
	process.env.STRATUM_CTX_CONFIG = "";
	const other = first(load(), "context", { messages }, ctx); // a new process on session B: default thresholds, nothing restored
	expect(stubbed(other)).toBe(false);
	sid = "A";
	const resumed = first(load(), "context", { messages }, ctx); // a new process resuming A: its decisions come back
	expect(stubbed(resumed)).toBe(true);
	const starts = telemetry(archiveDir).filter(row => row.kind === "start");
	expect(starts.at(-1)).toMatchObject({ session: "A", restoredDecisions: 1 });
});

test("append-only models get no history rewrite, and the reason is logged", () => {
	process.env.STRATUM_CTX_ARCHIVE_DIR = join(root, "archive");
	const handlers = load();
	const ctx = { cwd: root, model: { provider: "anthropic", id: "claude-opus-5-5" }, sessionManager: { getSessionId: () => "s" } };
	expect(first(handlers, "context", { messages: [{ role: "user", content: "x" }] }, ctx)).toBeUndefined();
	expect(telemetry(join(root, "archive")).some(row => row.skipped === "append-only model")).toBe(true);
});

test("a handler error leaves the host's data unchanged", () => {
	process.env.STRATUM_CTX_ARCHIVE_DIR = join(root, "archive");
	const handlers = load();
	const ctx = { cwd: root, model: { provider: "zai", id: "glm" }, sessionManager: { getSessionId: () => { throw new Error("boom"); } } };
	// A malformed event must not throw into the host.
	expect(() => first(handlers, "context", { messages: null }, ctx)).not.toThrow();
	expect(() => first(handlers, "tool_result", { toolName: "bash", content: null, input: null }, ctx)).not.toThrow();
	expect(() => first(handlers, "before_provider_request", { payload: null }, ctx)).not.toThrow();
});

test("switching back to an earlier session keeps its runtime: no second card, no second start record", () => {
	const handlers = load();
	let sid = "A";
	const ctx = { cwd: root, model: { provider: "zai", id: "glm-5.3-flash" },
		sessionManager: { getArtifactsDir: () => join(root, `art-${sid}`), getSessionId: () => sid } };
	expect(first(handlers, "before_agent_start", { prompt: "task one" }, ctx)?.message?.content).toContain("repo card");
	sid = "B";
	first(handlers, "before_agent_start", { prompt: "task two" }, ctx);
	sid = "A";
	expect(first(handlers, "before_agent_start", { prompt: "task three" }, ctx)?.message).toBeUndefined();
	expect(telemetry(join(root, "art-A", "stratum-ctx")).filter(row => row.kind === "start")).toHaveLength(1);
});
