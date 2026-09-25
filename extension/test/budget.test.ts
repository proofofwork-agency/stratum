import { afterEach, beforeEach, describe, expect, test } from "bun:test";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { budgetLimit, DEFAULT_TURN_BUDGET, TurnBudget } from "../budget";
import { readConfig } from "../config";
import stratumContext from "../index";

describe("TurnBudget", () => {
	test("warns once ten turns before the limit, then blocks every tool call at the limit", () => {
		const b = new TurnBudget(30);
		for (let i = 0; i < 19; i++) b.noteTurn();
		expect(b.warning()).toBeUndefined();
		expect(b.blockReason()).toBeUndefined();
		b.noteTurn(); // turn 20 = limit - 10
		expect(b.warning()).toContain("20 of its 30 model turns; 10 remain");
		expect(b.warning()).toBeUndefined(); // once per task
		for (let i = 0; i < 9; i++) b.noteTurn();
		expect(b.blockReason()).toBeUndefined(); // 29 turns
		b.noteTurn();
		expect(b.blockReason()).toContain("tool calls are blocked");
		expect(b.blockReason()).toContain("Do not call any more tools");
		expect(b.blocked).toBe(2);
	});

	test("a new task starts a fresh budget", () => {
		const b = new TurnBudget(20);
		for (let i = 0; i < 25; i++) b.noteTurn();
		expect(b.blockReason()).toBeDefined();
		b.newTask();
		expect(b.turns).toBe(0);
		expect(b.blocked).toBe(0);
		expect(b.blockReason()).toBeUndefined();
	});

	test("disabled budgets never warn or block", () => {
		const b = new TurnBudget(undefined);
		for (let i = 0; i < 500; i++) b.noteTurn();
		expect(b.warning()).toBeUndefined();
		expect(b.blockReason()).toBeUndefined();
	});

	test("STRATUM_CTX_BUDGET parsing", () => {
		expect(budgetLimit(undefined)).toBeUndefined(); // opt-in since the 1.1 check
		expect(budgetLimit("")).toBeUndefined();
		expect(budgetLimit("on")).toBe(DEFAULT_TURN_BUDGET);
		expect(budgetLimit("1")).toBe(DEFAULT_TURN_BUDGET);
		expect(budgetLimit("off")).toBeUndefined();
		expect(budgetLimit("0")).toBeUndefined();
		expect(budgetLimit("120")).toBe(120);
		expect(budgetLimit("5")).toBeUndefined(); // invalid: the default, off
		expect(readConfig({}).budget).toBeUndefined();
		expect(readConfig({ STRATUM_CTX_BUDGET: "on" }).budget).toBe(DEFAULT_TURN_BUDGET);
		expect(readConfig({ STRATUM_CTX_BUDGET: "off" }).budget).toBeUndefined();
		expect(readConfig({ STRATUM_CTX_BUDGET: "lots" }).warnings[0]).toContain("STRATUM_CTX_BUDGET");
		expect(readConfig({ STRATUM_CTX_BUDGET: "lots" }).budget).toBeUndefined();
		expect(readConfig({ STRATUM_CTX_BUDGET: "150" }).warnings).toEqual([]);
		for (const bad of ["5", "10001", "80.5", "lots"]) {
			const c = readConfig({ STRATUM_CTX_BUDGET: bad });
			expect(c.budget).toBeUndefined();
			expect(c.warnings).toEqual([expect.stringContaining("using off")]);
		}
		expect(readConfig({ STRATUM_CTX_BUDGET: " on " }).budget).toBe(DEFAULT_TURN_BUDGET);
		expect(readConfig({ STRATUM_CTX_BUDGET: " on " }).warnings).toEqual([]);
	});
});

describe("the budget through the extension's handlers", () => {
	const prior = { ...process.env };
	let root = "";
	beforeEach(() => {
		for (const key of Object.keys(process.env)) if (key.startsWith("STRATUM_CTX")) delete process.env[key];
		root = mkdtempSync(join(tmpdir(), "stratum-budget-"));
		process.env.STRATUM_CTX_ARCHIVE_DIR = join(root, "archive");
	});
	afterEach(() => {
		for (const key of Object.keys(process.env)) if (!(key in prior)) delete process.env[key];
		for (const [key, value] of Object.entries(prior)) process.env[key] = value;
		rmSync(root, { recursive: true, force: true });
	});
	type Handler = (event: any, ctx: any) => any;
	const load = () => {
		const handlers = new Map<string, Handler[]>();
		stratumContext({ on: (name: string, cb: Handler) => handlers.set(name, [...(handlers.get(name) ?? []), cb]) } as any);
		return handlers;
	};
	const emit = async (h: Map<string, Handler[]>, name: string, event: any, ctx: any) => {
		let last: any;
		for (const fn of h.get(name) ?? []) {
			const r = await fn(event, ctx);
			if (r !== undefined) {
				last = r;
				if (name === "tool_result" && r.content) event = { ...event, content: r.content }; // OMP chains content
				if (name === "tool_call" && r.block) return r;
			}
		}
		return name === "tool_result" ? event.content : last;
	};
	const ctx = { cwd: "/tmp", model: { provider: "zai", id: "glm-5.3-flash" }, sessionManager: { getSessionId: () => "s" } };
	const turn = (h: Map<string, Handler[]>) => emit(h, "turn_start", { type: "turn_start", turnIndex: 0, timestamp: 0 }, ctx);

	test("wrap-up note at turn 70, blocked tool calls from turn 80, reset by the next task", async () => {
		process.env.STRATUM_CTX_BUDGET = "on";
		const h = load();
		await emit(h, "before_agent_start", { prompt: "task one" }, ctx);
		for (let i = 0; i < 69; i++) await turn(h);
		expect(await emit(h, "tool_call", { toolName: "bash", input: { command: "ls" } }, ctx)).toBeUndefined();
		let content = await emit(h, "tool_result", { toolName: "bash", input: { command: "ls" }, content: [{ type: "text", text: "a" }] }, ctx);
		expect(JSON.stringify(content)).not.toContain("stratum budget");
		await turn(h); // turn 70
		content = await emit(h, "tool_result", { toolName: "read", input: { path: "x" }, content: [{ type: "text", text: "b" }] }, ctx);
		expect(content.at(-1).text).toContain("Wrap up now");
		for (let i = 0; i < 10; i++) await turn(h); // turn 80
		const blocked = await emit(h, "tool_call", { toolName: "edit", input: {} }, ctx);
		expect(blocked).toEqual({ block: true, reason: expect.stringContaining("tool calls are blocked") });
		await emit(h, "before_agent_start", { prompt: "task two" }, ctx);
		await turn(h);
		expect(await emit(h, "tool_call", { toolName: "edit", input: {} }, ctx)).toBeUndefined();
		const rows = readFileSync(join(root, "archive", "telemetry.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l));
		expect(rows.filter(r => r.kind === "budget").map(r => r.event)).toEqual(["warn", "block"]);
		expect(rows.find(r => r.kind === "start").budget).toBe(80);
	});

	test("provider retries and side requests do not count as turns", async () => {
		process.env.STRATUM_CTX_BUDGET = "on";
		const h = load();
		await emit(h, "before_agent_start", { prompt: "task" }, ctx);
		for (let i = 0; i < 200; i++) await emit(h, "before_provider_request", { payload: { messages: [] } }, ctx);
		expect(await emit(h, "tool_call", { toolName: "bash", input: {} }, ctx)).toBeUndefined();
	});

	test("a model that keeps calling blocked tools is aborted after three such turns, once", async () => {
		process.env.STRATUM_CTX_BUDGET = "20";
		const h = load();
		let aborts = 0;
		const actx = { ...ctx, abort: () => { aborts++; } };
		await emit(h, "before_agent_start", { prompt: "task" }, actx);
		for (let i = 0; i < 20; i++) await turn(h);
		const withTools = { type: "turn_end", turnIndex: 0, message: { role: "assistant", content: [{ type: "toolCall", id: "x", name: "bash", arguments: {} }] }, toolResults: [] };
		const textOnly = { type: "turn_end", turnIndex: 0, message: { role: "assistant", content: [{ type: "text", text: "report" }] }, toolResults: [] };
		await emit(h, "turn_end", textOnly, actx);
		await emit(h, "turn_end", withTools, actx);
		await emit(h, "turn_end", withTools, actx);
		expect(aborts).toBe(0);
		await emit(h, "turn_end", withTools, actx);
		expect(aborts).toBe(1);
		await emit(h, "turn_end", withTools, actx);
		expect(aborts).toBe(1);
	});

	test("by default (unset) there is no budget: no note, no block, and the start record says off", async () => {
		const h = load();
		await emit(h, "before_agent_start", { prompt: "task" }, ctx);
		for (let i = 0; i < 200; i++) await turn(h);
		expect(await emit(h, "tool_call", { toolName: "bash", input: {} }, ctx)).toBeUndefined();
		const content = await emit(h, "tool_result", { toolName: "read", input: { path: "x" }, content: [{ type: "text", text: "b" }] }, ctx);
		expect(JSON.stringify(content)).not.toContain("stratum budget");
		const rows = readFileSync(join(root, "archive", "telemetry.jsonl"), "utf8").trim().split("\n").map(l => JSON.parse(l));
		expect(rows.find(r => r.kind === "start").budget).toBe("off");
		expect(rows.some(r => r.kind === "budget")).toBe(false);
	});

	test("unset, it registers exactly 1.0's handlers; on, it adds the four budget handlers; the master switch still wins", () => {
		const names = () => {
			const list: string[] = [];
			stratumContext({ on: (name: string) => list.push(name) } as any);
			return list;
		};
		const v10 = ["before_agent_start", "context", "before_provider_request", "tool_result", "tool_result", "tool_result"];
		expect(names()).toEqual(v10); // the v1.0.0 extension registers this same list with default settings
		process.env.STRATUM_CTX_BUDGET = "on";
		expect(names()).toEqual([...v10, "turn_start", "turn_end", "tool_call", "tool_result"]);
		process.env.STRATUM_CTX = "off";
		expect(names()).toEqual([]);
	});

	test("STRATUM_CTX_BUDGET=off never blocks", async () => {
		process.env.STRATUM_CTX_BUDGET = "off";
		const h = load();
		await emit(h, "before_agent_start", { prompt: "task" }, ctx);
		for (let i = 0; i < 200; i++) await turn(h);
		expect(await emit(h, "tool_call", { toolName: "bash", input: {} }, ctx)).toBeUndefined();
	});
});
