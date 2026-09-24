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
async function first(handlers: Map<string, Handler[]>, name: string, event: any, ctx: any): Promise<any> {
	for (const h of handlers.get(name) ?? []) {
		const r = await h(event, ctx);
		if (r !== undefined) return r;
	}
	return undefined;
}
const telemetry = (dir: string) => readFileSync(join(dir, "telemetry.jsonl"), "utf8").trim().split("\n").map(line => JSON.parse(line));
const GLM = { provider: "zai", id: "glm-5.3-flash" };

/** What OMP does after a prompt: the agent runs, so `context` sees the prompt and the hidden message. */
async function runTurn(handlers: Map<string, Handler[]>, ctx: any, prompt: string, hidden?: string) {
	const messages: any[] = [{ role: "user", content: prompt }];
	if (hidden) messages.push({ role: "custom", customType: "stratum-briefing", content: hidden, display: false });
	messages.push({ role: "assistant", content: [{ type: "text", text: "ok" }] });
	await first(handlers, "context", { messages }, ctx);
}

test("with no environment, the 1.0 defaults are active", async () => {
	const handlers = load();
	for (const name of ["before_agent_start", "context", "before_provider_request", "tool_result"]) expect(handlers.has(name)).toBe(true);
	const ctx = { cwd: root, model: GLM, sessionManager: { getArtifactsDir: () => join(root, "art"), getSessionId: () => "s1" } };
	const result = await first(handlers, "before_agent_start", { prompt: "Fix a", systemPrompt: ["base"] }, ctx);
	expect(result.message.content).toContain("[stratum repo card");
	expect(result.systemPrompt).toHaveLength(2);
	const start = telemetry(join(root, "art", "stratum-ctx")).find(row => row.kind === "start");
	expect(start).toMatchObject({ version: VERSION, session: "s1", slim: false, card: true, specHits: true, briefing: false, tailGuard: "off", warnings: [] });
	expect(start.ws.evictAtUserBoundary).toBe(false);
});

test("STRATUM_CTX=off registers nothing", () => {
	process.env.STRATUM_CTX = "off";
	expect(load().size).toBe(0);
});

test("the card is injected once it is needed and not again after the model has seen it", async () => {
	const handlers = load();
	const ctx = { cwd: root, model: GLM, sessionManager: { getArtifactsDir: () => join(root, "art"), getSessionId: () => "s" } };
	const one = await first(handlers, "before_agent_start", { prompt: "task one" }, ctx);
	// OMP may emit again and keep only the last result (e.g. MCP tools connected meanwhile).
	const again = await first(handlers, "before_agent_start", { prompt: "task one" }, ctx);
	expect(one.message.content).toContain("repo card");
	expect(again.message.content).toContain("repo card");
	await runTurn(handlers, ctx, "task one", again.message.content);
	expect((await first(handlers, "before_agent_start", { prompt: "task two" }, ctx))?.message).toBeUndefined();
});

test("on an append-only (Claude-family) model the card is also injected only once", async () => {
	const handlers = load();
	const ctx = { cwd: root, model: { provider: "anthropic", id: "claude-opus-5-5" },
		sessionManager: { getArtifactsDir: () => join(root, "art"), getSessionId: () => "c" } };
	const one = await first(handlers, "before_agent_start", { prompt: "task one" }, ctx);
	expect(one.message.content).toContain("repo card");
	await runTurn(handlers, ctx, "task one", one.message.content);
	expect((await first(handlers, "before_agent_start", { prompt: "task two" }, ctx))?.message).toBeUndefined();
});

test("a resumed session whose history holds the card gets no second card", async () => {
	const handlers = load();
	const card = "[stratum repo card: detected locally from manifests; commands are not verified]";
	const branch = [{ type: "message", message: { role: "user", content: "old task" } },
		{ type: "custom_message", customType: "stratum-briefing", content: card, display: false }];
	const ctx = { cwd: root, model: GLM, sessionManager: { getArtifactsDir: () => join(root, "art"), getSessionId: () => "resumed", getBranch: () => branch } };
	expect((await first(handlers, "before_agent_start", { prompt: "new task" }, ctx))?.message).toBeUndefined();
	expect(telemetry(join(root, "art", "stratum-ctx")).find(row => row.kind === "start")?.cardSeen).toBe(true);
});

test("state is per session: a switch starts fresh, re-injects the card and keeps telemetry apart", async () => {
	const handlers = load();
	let sid = "A";
	const ctx = { cwd: root, model: GLM, sessionManager: { getArtifactsDir: () => join(root, `art-${sid}`), getSessionId: () => sid } };
	const a = await first(handlers, "before_agent_start", { prompt: "task one" }, ctx);
	expect(a.message.content).toContain("repo card");
	await runTurn(handlers, ctx, "task one", a.message.content);
	expect((await first(handlers, "before_agent_start", { prompt: "task two" }, ctx))?.message).toBeUndefined();
	sid = "B";
	expect((await first(handlers, "before_agent_start", { prompt: "task three" }, ctx))?.message?.content).toContain("repo card");
	const startsA = telemetry(join(root, "art-A", "stratum-ctx")).filter(row => row.kind === "start");
	const startsB = telemetry(join(root, "art-B", "stratum-ctx")).filter(row => row.kind === "start");
	expect(startsA.map(row => row.session)).toEqual(["A"]);
	expect(startsB).toEqual([expect.objectContaining({ session: "B", previousSession: "A" })]);
});

test("switching back to an earlier session keeps its runtime: no second card, no second start record", async () => {
	const handlers = load();
	let sid = "A";
	const ctx = { cwd: root, model: GLM, sessionManager: { getArtifactsDir: () => join(root, `art-${sid}`), getSessionId: () => sid } };
	const a = await first(handlers, "before_agent_start", { prompt: "task one" }, ctx);
	await runTurn(handlers, ctx, "task one", a.message.content);
	sid = "B";
	await first(handlers, "before_agent_start", { prompt: "task two" }, ctx);
	sid = "A";
	expect((await first(handlers, "before_agent_start", { prompt: "task three" }, ctx))?.message).toBeUndefined();
	expect(telemetry(join(root, "art-A", "stratum-ctx")).filter(row => row.kind === "start")).toHaveLength(1);
});

const EAGER_BOUNDARY = JSON.stringify({ evictAtUserBoundary: true, boundaryProtectRecent: 0, protectRecentAssistant: 1, minResultChars: 10,
	checkpointMinTokens: 1, checkpointMinFraction: 0, horizonFactor: 100 });
const twoIssues = [
	{ role: "user", content: "first issue" },
	{ role: "assistant", content: [{ type: "toolCall", id: "c1", name: "bash", arguments: { command: "echo first" } }] },
	{ role: "toolResult", toolCallId: "c1", content: [{ type: "text", text: "x".repeat(8000) }] },
	{ role: "assistant", content: [{ type: "text", text: "done" }] },
	{ role: "user", content: "second issue" },
];
const stubbed = (out: any) => JSON.stringify(out?.messages ?? []).includes("[stratum:");

test("a session's decisions are restored when it resumes, and do not leak into another session", async () => {
	process.env.STRATUM_CTX_CONFIG = EAGER_BOUNDARY;
	const archiveDir = join(root, "archive");
	process.env.STRATUM_CTX_ARCHIVE_DIR = archiveDir;
	let sid = "A";
	const ctx = { cwd: root, model: GLM, sessionManager: { getSessionId: () => sid } };
	expect(stubbed(await first(load(), "context", { messages: twoIssues }, ctx))).toBe(true);
	expect(existsSync(join(archiveDir, "state-A.json"))).toBe(true);
	sid = "B";
	process.env.STRATUM_CTX_CONFIG = "";
	expect(stubbed(await first(load(), "context", { messages: twoIssues }, ctx))).toBe(false); // a new process on B: nothing restored
	sid = "A";
	expect(stubbed(await first(load(), "context", { messages: twoIssues }, ctx))).toBe(true); // a new process resuming A
	const starts = telemetry(archiveDir).filter(row => row.kind === "start");
	expect(starts.at(-1)).toMatchObject({ session: "A", restoredDecisions: 1 });
});

test("a fork continues from its parent's decisions, so the first call after it is unchanged", async () => {
	process.env.STRATUM_CTX_CONFIG = EAGER_BOUNDARY;
	process.env.STRATUM_CTX_ARCHIVE_DIR = join(root, "archive");
	const handlers = load();
	let sid = "parent";
	let header: { parentSession?: string } | undefined;
	const ctx = { cwd: root, model: GLM, sessionManager: { getSessionId: () => sid, getHeader: () => header } };
	const before = await first(handlers, "context", { messages: twoIssues }, ctx);
	expect(stubbed(before)).toBe(true);
	sid = "child";
	header = { parentSession: "parent" };
	process.env.STRATUM_CTX_CONFIG = "";
	const after = await first(handlers, "context", { messages: twoIssues }, ctx);
	expect(JSON.stringify(after.messages)).toBe(JSON.stringify(before.messages));
	const start = telemetry(join(root, "archive")).filter(row => row.kind === "start").at(-1);
	expect(start).toMatchObject({ session: "child", inheritedFrom: "parent", restoredDecisions: 1 });
});

test("append-only models get no history rewrite, and the reason is logged", async () => {
	process.env.STRATUM_CTX_ARCHIVE_DIR = join(root, "archive");
	const handlers = load();
	const ctx = { cwd: root, model: { provider: "anthropic", id: "claude-opus-5-5" }, sessionManager: { getSessionId: () => "s" } };
	expect(await first(handlers, "context", { messages: [{ role: "user", content: "x" }] }, ctx)).toBeUndefined();
	expect(telemetry(join(root, "archive")).some(row => row.skipped === "append-only model")).toBe(true);
});

test("a relative archive directory resolves against the session's working directory", async () => {
	process.env.STRATUM_CTX_ARCHIVE_DIR = "rel-archive";
	const handlers = load();
	const ctx = { cwd: root, model: GLM, sessionManager: { getSessionId: () => "s" } };
	await first(handlers, "before_agent_start", { prompt: "task" }, ctx);
	expect(existsSync(join(root, "rel-archive", "telemetry.jsonl"))).toBe(true);
});

test("a handler error leaves the host's data unchanged", async () => {
	process.env.STRATUM_CTX_ARCHIVE_DIR = join(root, "archive");
	const handlers = load();
	const ctx = { cwd: root, model: GLM, sessionManager: { getSessionId: () => { throw new Error("boom"); } } };
	// Malformed events must not throw into the host.
	for (const [name, event] of [["context", { messages: null }], ["tool_result", { toolName: "bash", content: null, input: null }],
		["tool_result", { toolName: "edit", content: null, input: { path: 7 } }], ["before_provider_request", { payload: null }],
		["before_agent_start", { prompt: null, systemPrompt: "not an array" }]] as const) {
		let threw = false;
		try {
			await first(handlers, name, event, ctx);
		} catch {
			threw = true;
		}
		expect(threw).toBe(false);
	}
});
