import { describe, expect, test } from "bun:test";
import { applyWorkingSet, basePath, DEFAULT_CONFIG, type Msg, newState, validateState, type WorkingSetConfig } from "../working-set";

const big = (label: string, n: number) => Array.from({ length: n }, (_, i) => `${i + 1}:${label} line ${i} ${"x".repeat(40)}`).join("\n");

let seq = 0;
function call(name: string, args: Record<string, unknown>, thinking = "thinking about it ".repeat(20)): { a: Msg; id: string } {
	const id = `call_${++seq}`;
	return { id, a: { role: "assistant", content: [{ type: "thinking", thinking }, { type: "toolCall", id, name, arguments: args }] } };
}
const result = (id: string, name: string, text: string): Msg => ({ role: "toolResult", toolCallId: id, toolName: name, isError: false, content: [{ type: "text", text }] });

/** A session: read a.ts, edit a.ts with a large patch, re-read a.ts, grep, then several small steps. */
function session(extraSteps = 8): Msg[] {
	const msgs: Msg[] = [{ role: "user", content: "Fix the off-by-one in `window.clamp`" }];
	const r1 = call("read", { path: "src/a.ts" });
	msgs.push(r1.a, result(r1.id, "read", `[src/a.ts#1A2B]\n${big("a", 300)}`));
	const e1 = call("edit", { input: `*** Begin Patch\n[src/a.ts#1A2B]\nPUT 3.=40:\n${"+new code line\n".repeat(120)}*** End Patch` });
	msgs.push(e1.a, result(e1.id, "edit", "Applied 1 patch to src/a.ts"));
	const r2 = call("read", { path: "src/a.ts" });
	msgs.push(r2.a, result(r2.id, "read", `[src/a.ts#9F9F]\n${big("a2", 300)}`));
	const g1 = call("grep", { pattern: "clamp", path: "src" });
	msgs.push(g1.a, result(g1.id, "grep", big("grep", 120)));
	for (let i = 0; i < extraSteps; i++) {
		const s = call("bash", { command: `echo step ${i}` });
		msgs.push(s.a, result(s.id, "bash", `step ${i}`));
	}
	return msgs;
}

function memArchive() {
	const store = new Map<string, string>();
	return {
		store,
		put: (t: string) => {
			const path = `/arch/${store.size + 1}.txt`;
			store.set(path, t);
			return { path, lines: t.split("\n").length };
		},
	};
}

const EAGER: WorkingSetConfig = { ...DEFAULT_CONFIG, checkpointMinTokens: 100, checkpointMinFraction: 0, inputToCacheReadPriceRatio: 1, ageOutAfter: 0, protectRecentAssistant: 4 };

describe("basePath", () => {
	test("strips inline selectors", () => {
		expect(basePath("src/a.ts:10-20")).toBe("src/a.ts");
		expect(basePath("./src/a.ts:raw")).toBe("src/a.ts");
		expect(basePath("src/a.ts:-60")).toBe("src/a.ts");
		expect(basePath("src/a.ts")).toBe("src/a.ts");
	});
});

describe("P1 reasoning replay control", () => {
	test("keeps all reasoning by default (evidence: dropping it hurts multi-step tool use)", () => {
		const msgs = session();
		const out = applyWorkingSet(msgs, newState());
		expect(out.stats.reasoningCharsDropped).toBe(0);
		expect(JSON.stringify(out.messages)).toBe(JSON.stringify(msgs));
	});

	test("explicit keepReasoningLast:0 drops replayed reasoning deterministically, without mutating input", () => {
		const msgs = session();
		const state = newState();
		const cfg = { ...DEFAULT_CONFIG, keepReasoningLast: 0 };
		const a = applyWorkingSet(msgs, state, cfg);
		const b = applyWorkingSet(msgs, state, cfg);
		expect(JSON.stringify(a.messages)).not.toContain('"thinking"');
		expect(a.stats.reasoningCharsDropped).toBeGreaterThan(0);
		expect(JSON.stringify(a.messages)).toBe(JSON.stringify(b.messages));
		expect(JSON.stringify(msgs)).toContain('"thinking"');
	});

	test("at a checkpoint, reasoning before the protected tail is cleared; sticky; tail untouched", () => {
		const msgs = session(14);
		const state = newState();
		const first = applyWorkingSet(msgs, state, EAGER, memArchive());
		expect(first.checkpointCommitted).toBe(true);
		expect(state.reasoningCutoff).toBeGreaterThan(0);
		const assistants = first.messages.filter(m => m.role === "assistant");
		const withThinking = assistants.map(m => (m.content as { type: string }[]).some(b => b.type === "thinking"));
		expect(withThinking.slice(0, state.reasoningCutoff!).every(x => !x)).toBe(true);
		expect(withThinking.slice(-4).every(x => x)).toBe(true);
		const again = applyWorkingSet(msgs, state, { ...EAGER, checkpointMinTokens: 1e9 }, memArchive());
		expect(JSON.stringify(again.messages)).toBe(JSON.stringify(first.messages));
	});

	test("can keep the most recent reasoning", () => {
		const out = applyWorkingSet(session(), newState(), { ...DEFAULT_CONFIG, keepReasoningLast: 1 });
		const withThinking = out.messages.filter(m => Array.isArray(m.content) && m.content.some(b => b.type === "thinking"));
		expect(withThinking.length).toBe(1);
		expect(withThinking[0]).toBe(out.messages.filter(m => m.role === "assistant").at(-1)!);
	});
});

describe("P2 checkpoint eviction", () => {
	test("is disabled without an archiver (fail open)", () => {
		const out = applyWorkingSet(session(), newState(), EAGER);
		expect(out.checkpointCommitted).toBe(false);
		expect(JSON.stringify(out.messages)).toContain("a line 299");
	});

	test("does not commit below the checkpoint threshold", () => {
		const state = newState();
		const out = applyWorkingSet(session(), state, { ...EAGER, checkpointMinTokens: 1e9 }, memArchive());
		expect(out.checkpointCommitted).toBe(false);
		expect(Object.keys(state.decisions).length).toBe(0);
		expect(out.stats.newEvictableChars).toBeGreaterThan(0);
	});

	test("evicts a view only when the file was WRITTEN later; re-reads do not supersede", () => {
		const arch = memArchive();
		const state = newState();
		const out = applyWorkingSet(session(), state, EAGER, arch);
		expect(out.checkpointCommitted).toBe(true);
		expect(Object.values(state.decisions).some(d => d.kind === "written-view" && (d.chars ?? 0) > 1200)).toBe(true);
		const texts = out.messages.map(m => JSON.stringify(m.content));
		expect(texts[2]).toContain("earlier view of read src/a.ts");
		expect(texts[2]).toMatch(/read \/arch\/\d+\.txt:1-301/);
		// The later full read stays intact (not written afterwards).
		expect(texts[6]).toContain("a2 line 299");
		// The archive holds the exact evicted text.
		expect([...arch.store.values()].some(t => t.includes("a line 299") && t.startsWith("[src/a.ts#1A2B]"))).toBe(true);
	});

	test("archives old call arguments and points to them", () => {
		const arch = memArchive();
		const out = applyWorkingSet(session(), newState(), EAGER, arch);
		const editCall = JSON.stringify(out.messages[3].content);
		expect(editCall).toContain("argument elided after use");
		expect(editCall).toMatch(/read \/arch\/\d+\.txt:1-\d+/);
		expect([...arch.store.values()].some(t => t.includes("PUT 3.=40:") && t.includes("+new code line"))).toBe(true);
		expect(out.messages.length).toBe(session().length);
	});

	test("an archive failure means no eviction for that item", () => {
		const failing = { put: () => undefined };
		const state = newState();
		const out = applyWorkingSet(session(), state, { ...EAGER, stripReasoningAtCheckpoint: false }, failing);
		expect(out.checkpointCommitted).toBe(false);
		expect(Object.keys(state.decisions).length).toBe(0);
		expect(out.stats.archiveFailures).toBeGreaterThan(0);
		expect(JSON.stringify(out.messages)).toContain("a line 299");
	});

	test("never evicts results containing non-text blocks", () => {
		const msgs = session();
		msgs[2] = { ...msgs[2], content: [...(msgs[2].content as { type: string }[]), { type: "image", data: "AAAA", mimeType: "image/png" }] };
		const out = applyWorkingSet(msgs, newState(), EAGER, memArchive());
		expect(JSON.stringify(out.messages[2].content)).toContain("image/png");
		expect(JSON.stringify(out.messages[2].content)).toContain("a line 299");
	});

	test("decisions are sticky: later calls re-apply identical stubs (cache-stable prefix)", () => {
		const arch = memArchive();
		const state = newState();
		const msgs = session();
		const first = applyWorkingSet(msgs, state, EAGER, arch);
		const s = call("bash", { command: "echo later" });
		const more = [...msgs, s.a, result(s.id, "bash", "later")];
		const second = applyWorkingSet(more, state, { ...EAGER, checkpointMinTokens: 1e9 }, arch);
		expect(JSON.stringify(second.messages.slice(0, first.messages.length))).toBe(JSON.stringify(first.messages));
		expect(second.checkpointCommitted).toBe(false);
	});

	test("break-even over the affected suffix blocks unprofitable checkpoints", () => {
		const out = applyWorkingSet(session(0), newState(), { ...EAGER, inputToCacheReadPriceRatio: 1e6 }, memArchive());
		expect(out.checkpointCommitted).toBe(false);
	});

	test("aged bulky results are evicted after ageOutAfter steps", () => {
		const out = applyWorkingSet(session(14), newState(), { ...EAGER, ageOutAfter: 10 }, memArchive());
		expect(JSON.stringify(out.messages[8].content)).toContain("aged grep");
	});

	test("validateState drops decisions whose archive is missing", () => {
		const arch = memArchive();
		const state = newState();
		applyWorkingSet(session(), state, EAGER, arch);
		const keys = Object.keys(state.decisions);
		expect(keys.length).toBeGreaterThan(0);
		const firstPath = state.decisions[keys[0]].archive[0];
		const v = validateState(state, p => p !== firstPath && arch.store.has(p));
		expect(Object.keys(v.decisions).length).toBe(keys.length - 1);
	});

	test("unknown roles and plain messages pass through untouched", () => {
		const msgs: Msg[] = [{ role: "user", content: "hi" }, { role: "custom", content: "x" }, { role: "assistant", content: [{ type: "text", text: "hello" }] }];
		const out = applyWorkingSet(msgs, newState(), EAGER, memArchive());
		expect(out.messages[0]).toBe(msgs[0]);
		expect(out.messages[1]).toBe(msgs[1]);
		expect(out.messages[2]).toBe(msgs[2]);
	});
});

describe("v3 activation gate (off by default)", () => {
	test("defaults keep v2 behaviour: no gate, no boundary eviction", () => {
		expect(DEFAULT_CONFIG.activateAtPromptTokens).toBe(0);
		expect(DEFAULT_CONFIG.activateAtUserTurn).toBe(0);
		expect(DEFAULT_CONFIG.evictAtUserBoundary).toBe(false);
	});

	test("a prompt-size gate blocks commits below the threshold and opens (sticky) above it", () => {
		const msgs = session();
		const closed = newState();
		const r1 = applyWorkingSet(msgs, closed, { ...EAGER, activateAtPromptTokens: 10_000_000 }, memArchive());
		expect(r1.checkpointCommitted).toBe(false);
		expect(closed.activated).toBeUndefined();
		expect(JSON.stringify(r1.messages)).toBe(JSON.stringify(msgs));
		const open = newState();
		const r2 = applyWorkingSet(msgs, open, { ...EAGER, activateAtPromptTokens: 1000 }, memArchive());
		expect(r2.checkpointCommitted).toBe(true);
		expect(open.activated).toBe(true);
		expect(validateState(open, () => true).activated).toBe(true);
	});

	test("a user-turn gate opens only from the Nth user message", () => {
		const cfg = { ...EAGER, activateAtUserTurn: 2 };
		const msgs = session();
		const st = newState();
		expect(applyWorkingSet(msgs, st, cfg, memArchive()).checkpointCommitted).toBe(false);
		const two: Msg[] = [...msgs, { role: "user", content: "Next task: also handle negative widths" }];
		const s = call("bash", { command: "echo next" });
		two.push(s.a, result(s.id, "bash", "next"));
		expect(applyWorkingSet(two, st, cfg, memArchive()).checkpointCommitted).toBe(true);
		expect(st.activated).toBe(true);
	});
});

describe("v3 issue-boundary eviction (off by default)", () => {
	/** Task 1 reads a big file; task 2 starts with a new user message and takes two small steps. */
	function twoTasks(): { msgs: Msg[]; readId: string } {
		const msgs: Msg[] = [{ role: "user", content: "Task 1: fix clamp" }];
		const r = call("read", { path: "src/big.ts" });
		msgs.push(r.a, result(r.id, "read", big("big", 400)));
		for (let i = 0; i < 3; i++) {
			const s = call("bash", { command: `echo t1-${i}` });
			msgs.push(s.a, result(s.id, "bash", `t1-${i}`));
		}
		msgs.push({ role: "user", content: "Task 2: add a changelog entry" });
		for (let i = 0; i < 2; i++) {
			const s = call("bash", { command: `echo t2-${i}` });
			msgs.push(s.a, result(s.id, "bash", `t2-${i}`));
		}
		return { msgs, readId: r.id };
	}
	// Regular rules alone would evict nothing here: long age-out and a wide protected tail.
	const LATE: WorkingSetConfig = { ...EAGER, ageOutAfter: 100, protectRecentAssistant: 2 };

	test("without the boundary flag, a young result of an earlier task stays", () => {
		const { msgs, readId } = twoTasks();
		const st = newState();
		applyWorkingSet(msgs, st, LATE, memArchive());
		expect(st.decisions[`r:${readId}`]).toBeUndefined();
	});

	test("steering and agent-sent user messages do not start a new task", () => {
		const BOUNDARY = { ...LATE, evictAtUserBoundary: true, boundaryProtectRecent: 1 };
		for (const extra of [{ steering: true }, { attribution: "agent" }]) {
			const { msgs, readId } = twoTasks();
			const task2 = msgs.findIndex(m => m.role === "user" && m.content === "Task 2: add a changelog entry");
			msgs[task2] = { ...msgs[task2], ...extra };
			const st = newState();
			applyWorkingSet(msgs, st, BOUNDARY, memArchive());
			expect(st.decisions[`r:${readId}`]).toBeUndefined();
		}
	});

	test("with the flag, an earlier task's bulky result is stubbed with an honest label", () => {
		const { msgs, readId } = twoTasks();
		const st = newState();
		const out = applyWorkingSet(msgs, st, { ...LATE, evictAtUserBoundary: true, boundaryProtectRecent: 1 }, memArchive());
		expect(out.checkpointCommitted).toBe(true);
		expect(st.decisions[`r:${readId}`]?.kind).toBe("earlier-task");
		const stub = JSON.stringify(out.messages.find(m => m.toolCallId === readId));
		expect(stub).toContain("result from an earlier task");
		expect(stub).toContain("exact text: read /arch/");
	});

	test("the last N turns before the boundary stay protected", () => {
		const { msgs, readId } = twoTasks();
		const st = newState();
		applyWorkingSet(msgs, st, { ...LATE, evictAtUserBoundary: true, boundaryProtectRecent: 4 }, memArchive());
		expect(st.decisions[`r:${readId}`]).toBeUndefined();
	});

	test("results of the current task are never boundary-evicted", () => {
		const { msgs } = twoTasks();
		const r = call("read", { path: "src/cur.ts" });
		msgs.push(r.a, result(r.id, "read", big("cur", 400)));
		const s = call("bash", { command: "echo after" });
		msgs.push(s.a, result(s.id, "bash", "after"));
		const st = newState();
		applyWorkingSet(msgs, st, { ...LATE, evictAtUserBoundary: true, boundaryProtectRecent: 0 }, memArchive());
		expect(st.decisions[`r:${r.id}`]).toBeUndefined();
	});
});

describe("reasoning cutoff under history changes", () => {
	const thinkingFlags = (messages: Msg[]) =>
		messages.filter(m => m.role === "assistant").map(m => (m.content as { type: string }[]).some(b => b.type === "thinking"));
	const FROZEN = { ...EAGER, checkpointMinTokens: 1e9 };

	test("the cutoff is anchored and follows its message when the host drops old turns", () => {
		const msgs = session(14);
		const state = newState();
		expect(applyWorkingSet(msgs, state, EAGER, memArchive()).checkpointCommitted).toBe(true);
		expect(state.reasoningAnchor).toBeDefined();
		const cutoff = state.reasoningCutoff!;
		// Host compaction: the first three assistant turns and their results become a summary.
		const firstKept = msgs.findIndex((m, i) => m.role === "assistant" && msgs.slice(0, i).filter(x => x.role === "assistant").length === 3);
		const compacted: Msg[] = [{ role: "user", content: "summary of earlier work" }, ...msgs.slice(firstKept)];
		const flags = thinkingFlags(applyWorkingSet(compacted, state, FROZEN, memArchive()).messages);
		expect(flags.slice(0, cutoff - 3).every(x => !x)).toBe(true);
		expect(flags.slice(cutoff - 3).every(x => x)).toBe(true);
	});

	test("when the anchored message is gone (another branch or session), the cutoff lapses", () => {
		const state = newState();
		applyWorkingSet(session(14), state, EAGER, memArchive());
		expect(state.reasoningCutoff).toBeGreaterThan(0);
		const other = session(14); // fresh tool-call ids: none of the anchored history is present
		const out = applyWorkingSet(other, state, FROZEN, memArchive());
		expect(out.stats.reasoningCharsDropped).toBe(0);
		expect(thinkingFlags(out.messages).every(x => x)).toBe(true);
	});

	test("a stale cutoff without an anchor never strips the protected tail", () => {
		const msgs = session(3); // 7 assistant turns
		const state = { ...newState(), reasoningCutoff: 50 }; // e.g. a state file from an older version
		const flags = thinkingFlags(applyWorkingSet(msgs, state, FROZEN, memArchive()).messages);
		expect(flags.slice(-EAGER.protectRecentAssistant).every(x => x)).toBe(true);
	});

	test("validateState keeps the anchor", () => {
		const state = newState();
		applyWorkingSet(session(14), state, EAGER, memArchive());
		const kept = validateState(state, () => true);
		expect(kept.reasoningAnchor).toBe(state.reasoningAnchor);
		expect(kept.reasoningCutoff).toBe(state.reasoningCutoff);
	});
});

test("duplicate anchors: an unchanged history keeps the stored cutoff exactly", () => {
	// Text-only assistant turns with one shared timestamp have identical anchors.
	const msgs: Msg[] = [{ role: "user", content: "task" }];
	for (let i = 0; i < 16; i++) {
		msgs.push({ role: "assistant", timestamp: 1, content: [{ type: "thinking", thinking: "t".repeat(25_000) }, { type: "text", text: `step ${i}` }] });
		msgs.push({ role: "user", content: `ok ${i}` });
	}
	const state = newState();
	const first = applyWorkingSet(msgs, state, EAGER, memArchive());
	expect(first.checkpointCommitted).toBe(true);
	const cutoff = state.reasoningCutoff!;
	expect(cutoff).toBeGreaterThan(1);
	const again = applyWorkingSet(msgs, state, { ...EAGER, checkpointMinTokens: 1e9 }, memArchive());
	expect(JSON.stringify(again.messages)).toBe(JSON.stringify(first.messages));
});

test("after a same-session rewind the cutoff is re-based once and then stays append-only", () => {
	const msgs = session(14);
	const state = newState();
	expect(applyWorkingSet(msgs, state, EAGER, memArchive()).checkpointCommitted).toBe(true);
	// Rewind: drop the last two assistant turns (and what followed them) in the same session.
	const assistants = msgs.map((m, i) => (m.role === "assistant" ? i : -1)).filter(i => i >= 0);
	let history = msgs.slice(0, assistants[assistants.length - 2]);
	const FROZEN = { ...EAGER, checkpointMinTokens: 1e9 };
	let previous = applyWorkingSet(history, state, FROZEN, memArchive());
	expect(previous.rebased).toBe(true);
	for (let i = 0; i < 6; i++) {
		const step = call("bash", { command: `echo more ${i}` });
		history = [...history, step.a, result(step.id, "bash", `more ${i}`)];
		const next = applyWorkingSet(history, state, FROZEN, memArchive());
		expect(next.rebased).toBe(false);
		// Everything sent on the previous call is sent again unchanged.
		expect(JSON.stringify(next.messages.slice(0, previous.messages.length))).toBe(JSON.stringify(previous.messages));
		previous = next;
	}
});
