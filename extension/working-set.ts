// Cache-aligned working-set manager for agent message history.
//
// In real sessions ~98% of processed tokens is history re-sent on every call.
// This module shrinks that history, deterministically so the provider's prompt
// cache stays valid:
//   P1  Replayed reasoning: by default ALL reasoning is kept (evidence: dropping
//       prior reasoning costs 2-23 points on multi-step tool use for several model
//       families). Thinking is removed only from turns before a committed
//       checkpoint (like "clear thinking at compaction"), sticky afterwards.
//       Reasoning is not archived; exact recovery covers tool and source data.
//   P2  Checkpoint eviction: old bulky tool-call arguments, views of files
//       that were written later, and aged bulky text-only tool results are
//       replaced by stubs pointing at an exact archived copy, read back with
//       the host's native `read <path>:a-b`. Decisions are taken only at
//       checkpoints that pay for the one-time cache rebuild, and stay sticky
//       afterwards. Nothing is evicted unless its archive write succeeded.
//
// Pure function over plain message objects. No host imports, so it is unit-testable.

import { createHash } from "node:crypto";

export interface WorkingSetConfig {
	/** Number of most recent assistant messages that keep their thinking blocks (Infinity = never strip per call). */
	keepReasoningLast: number;
	/** At a committed checkpoint, also drop thinking from assistant turns before the protected tail. */
	stripReasoningAtCheckpoint: boolean;
	/** The last N assistant messages, and everything after the oldest of them, are never evicted. */
	protectRecentAssistant: number;
	/** Evict a tool result only if its text is at least this long. */
	minResultChars: number;
	/** Stub a string argument of an old tool call only if it is at least this long. */
	minArgChars: number;
	/** Age (in assistant messages) after which bulky results may be evicted. 0 = never. */
	ageOutAfter: number;
	/** Search/navigation results (grep, glob, find, ls): own protection window. 0 = protectRecentAssistant. */
	searchProtectRecent: number;
	/** Search/navigation results: own age-out. 0 = ageOutAfter. */
	searchAgeOutAfter: number;
	/** Checkpoint trigger: minimum new evictable tokens (estimate). */
	checkpointMinTokens: number;
	/** Checkpoint trigger: minimum new evictable share of the current prompt (estimate). */
	checkpointMinFraction: number;
	/** Uncached-input price divided by cached-read price (GLM-5.3-Flash: 0.15/0.03 = 5). */
	inputToCacheReadPriceRatio: number;
	/** Expected future calls = horizonFactor × calls so far (a conservative Lindy estimate). */
	horizonFactor: number;
	/** v3 activation gate: P2 may commit only once the prompt reaches this many tokens (0 = no size gate). */
	activateAtPromptTokens: number;
	/** v3 activation gate: ...or once the conversation holds at least this many user messages (0 = no turn gate). */
	activateAtUserTurn: number;
	/** v3 issue boundary: results and arguments from before the latest user message need no aging. */
	evictAtUserBoundary: boolean;
	/** With evictAtUserBoundary: the last N assistant turns before the latest user message stay protected. */
	boundaryProtectRecent: number;
}

export const DEFAULT_CONFIG: WorkingSetConfig = {
	keepReasoningLast: Number.POSITIVE_INFINITY,
	stripReasoningAtCheckpoint: true,
	protectRecentAssistant: 10,
	minResultChars: 1200,
	minArgChars: 600,
	ageOutAfter: 10,
	searchProtectRecent: 0,
	searchAgeOutAfter: 0,
	checkpointMinTokens: 6000,
	checkpointMinFraction: 0.15,
	inputToCacheReadPriceRatio: 5,
	horizonFactor: 0.5,
	activateAtPromptTokens: 0,
	activateAtUserTurn: 0,
	evictAtUserBoundary: false,
	boundaryProtectRecent: 3,
};

export type DecisionKind = "written-view" | "aged-result" | "earlier-task" | "old-args";

export interface Decision {
	kind: DecisionKind;
	/** Original content characters covered by this decision (before the stub). */
	chars?: number;
	/** Replacement text for results. */
	stub?: string;
	/** Replacement arguments for tool calls. */
	args?: Record<string, unknown>;
	/** Archive files backing this decision; if any is missing on load, the decision is dropped. */
	archive: string[];
}

export interface WorkingSetState {
	version: 2;
	/** Sticky decisions keyed by `r:<toolCallId>` (result) or `a:<toolCallId>` (arguments). */
	decisions: Record<string, Decision>;
	checkpoints: number;
	/** Assistant ordinal before which thinking blocks are dropped (set only at checkpoints). */
	reasoningCutoff?: number;
	/**
	 * Identity of the assistant message at `reasoningCutoff` when it was set (timestamp and first
	 * tool-call id). If the history changes under the extension (host compaction, a branch or a
	 * session switch), the cutoff follows this message, or lapses when it is gone.
	 */
	reasoningAnchor?: string;
	/** v3 activation gate opened (sticky; only set when a gate is configured). */
	activated?: boolean;
}

export function newState(): WorkingSetState {
	return { version: 2, decisions: {}, checkpoints: 0, reasoningCutoff: 0 };
}

/** Minimal structural message types. Unknown roles and blocks pass through untouched. */
export interface Block {
	type: string;
	text?: string;
	thinking?: string;
	id?: string;
	name?: string;
	arguments?: Record<string, unknown>;
	[key: string]: unknown;
}
export interface Msg {
	role: string;
	content?: string | Block[];
	toolCallId?: string;
	toolName?: string;
	isError?: boolean;
	usage?: { input?: number; cacheRead?: number; cacheWrite?: number; output?: number };
	[key: string]: unknown;
}

export interface Archiver {
	put(text: string, meta?: Record<string, unknown>): { path: string; lines: number } | undefined;
}

export interface ApplyResult {
	messages: Msg[];
	checkpointCommitted: boolean;
	/** The stored reasoning cutoff was re-based because the history changed under it; persist the state. */
	rebased: boolean;
	stats: {
		reasoningCharsDropped: number;
		evictedResultChars: number;
		evictedArgChars: number;
		newEvictableChars: number;
		affectedSuffixTokens: number;
		promptTokensEstimate: number;
		decisions: number;
		archiveFailures: number;
	};
}

const tok = (chars: number) => Math.ceil(chars / 3.6);

/** Stable identity of an assistant message: its timestamp and first tool-call id, if any. */
export function anchorOf(m: Msg | undefined): string | undefined {
	if (!m) return undefined;
	const ts = typeof m.timestamp === "number" ? String(m.timestamp) : "";
	let call = "";
	if (Array.isArray(m.content)) {
		for (const b of m.content) {
			if (b.type === "toolCall" && typeof b.id === "string") {
				call = b.id;
				break;
			}
		}
	}
	return ts || call ? `${ts}|${call}` : undefined;
}
const sha = (s: string) => createHash("sha256").update(s).digest("hex").slice(0, 12);

function allText(content: Msg["content"]): string | undefined {
	if (typeof content === "string") return content;
	if (!Array.isArray(content)) return undefined;
	if (content.some(b => b.type !== "text")) return undefined; // images or other blocks: never evict
	return content.map(b => b.text ?? "").join("\n");
}

/** Strip an inline selector (`path:10-20`, `path:raw`) from a read path. */
export function basePath(p: unknown): string | undefined {
	if (typeof p !== "string" || !p) return undefined;
	const m = /^(.*?)(?::(?:raw|conflicts|img|-?\d[\d,+\-]*)(?::raw)?(?::\d[\d,+\-]*)?)$/.exec(p);
	return (m ? m[1] : p).replace(/^\.\//, "");
}

const WRITE_TOOLS = new Set(["edit", "write", "ast_edit", "ast-edit", "apply_patch", "multiedit"]);
const VIEW_TOOLS = new Set(["read", "grep", "glob", "search", "find", "ls"]);
// Navigation output: its job is done once the agent has opened what it found.
const SEARCH_TOOLS = new Set(["grep", "glob", "search", "find", "ls"]);

/** Paths a write-like tool call touches: explicit `path` args plus hashline `[PATH#TAG]` headers. */
function touchedPaths(name: string, args: Record<string, unknown>): string[] {
	const out = new Set<string>();
	const p = basePath(args.path ?? args.file ?? args.file_path);
	if (p) out.add(p);
	for (const v of Object.values(args)) {
		if (typeof v !== "string") continue;
		for (const m of v.matchAll(/^\[([^\]#\n]+)#[0-9A-Fa-f]{2,8}\]/gm)) out.add(m[1].replace(/^\.\//, ""));
		if (name === "apply_patch" || v.includes("*** Update File:")) {
			for (const m of v.matchAll(/^\*\*\* (?:Update|Add|Delete) File: (.+)$/gm)) out.add(m[1].trim());
		}
	}
	return [...out];
}

interface CallInfo {
	id: string;
	name: string;
	args: Record<string, unknown>;
	assistantIdx: number; // ordinal of the assistant message, 0-based
	msgIdx: number; // index in the message list
}

interface Candidate {
	key: string;
	msgIdx: number;
	saved: number;
	/** Builds the decision, archiving payloads. Returns undefined if any archive write fails. */
	commit: (archiver: Archiver) => Decision | undefined;
}

/**
 * Apply the working-set policy to a message list. Returns new message objects
 * and never mutates the input. `state` is updated in place when a checkpoint commits.
 * Without an archiver, P2 is disabled (fail open) and only P1 applies.
 */
export function applyWorkingSet(
	messages: Msg[],
	state: WorkingSetState,
	config: WorkingSetConfig = DEFAULT_CONFIG,
	archiver?: Archiver,
): ApplyResult {
	const stats: ApplyResult["stats"] = {
		reasoningCharsDropped: 0,
		evictedResultChars: 0,
		evictedArgChars: 0,
		newEvictableChars: 0,
		affectedSuffixTokens: 0,
		promptTokensEstimate: 0,
		decisions: 0,
		archiveFailures: 0,
	};

	// ---- Index assistant messages and tool calls.
	const assistantPositions: number[] = [];
	const calls = new Map<string, CallInfo>();
	messages.forEach((m, i) => {
		if (m.role !== "assistant" || !Array.isArray(m.content)) return;
		const ord = assistantPositions.length;
		assistantPositions.push(i);
		for (const b of m.content) {
			if (b.type === "toolCall" && typeof b.id === "string") {
				calls.set(b.id, { id: b.id, name: String(b.name ?? ""), args: (b.arguments ?? {}) as Record<string, unknown>, assistantIdx: ord, msgIdx: i });
			}
		}
	});
	const nAssistant = assistantPositions.length;

	// ---- The reasoning cutoff in force. Without history changes this is the stored ordinal. If the
	// anchored message moved, the cutoff follows it; if it is gone, the cutoff lapses (all reasoning
	// is kept). Whatever the state says, reasoning in the protected tail is never removed.
	const storedCutoff = state.reasoningCutoff ?? 0;
	let currentCutoff = storedCutoff;
	if (storedCutoff > 0 && state.reasoningAnchor && anchorOf(messages[assistantPositions[storedCutoff]]) !== state.reasoningAnchor) {
		// The history changed under us (host compaction or a branch). Removing earlier turns can only
		// move the anchored message to an earlier position, so search downwards from the stored one.
		let ord = -1;
		for (let k = Math.min(storedCutoff, nAssistant - 1); k >= 0; k--) {
			if (anchorOf(messages[assistantPositions[k]]) === state.reasoningAnchor) {
				ord = k;
				break;
			}
		}
		currentCutoff = ord >= 0 ? ord : 0;
	}
	currentCutoff = Math.min(currentCutoff, Math.max(0, nAssistant - config.protectRecentAssistant));
	// Re-base (sticky): once the history moved under us, the cutoff in force becomes the stored one,
	// so later calls do not creep back towards the old position one turn at a time (a cache break
	// on every call). An unchanged, append-only history never gets here.
	let rebased = false;
	if (storedCutoff > 0 && currentCutoff !== storedCutoff) {
		state.reasoningCutoff = currentCutoff;
		state.reasoningAnchor = currentCutoff > 0 ? anchorOf(messages[assistantPositions[currentCutoff]]) : undefined;
		rebased = true;
	}

	// ---- Prompt size: prefer the provider-reported size of the latest call.
	const lastAssistant = nAssistant ? messages[assistantPositions[nAssistant - 1]] : undefined;
	const reported = lastAssistant?.usage ? (lastAssistant.usage.input ?? 0) + (lastAssistant.usage.cacheRead ?? 0) + (lastAssistant.usage.cacheWrite ?? 0) : 0;
	const serialLen = messages.map(m => JSON.stringify(m).length);
	const totalChars = serialLen.reduce((a, b) => a + b, 0);
	const promptTokens = reported > 0 ? reported : tok(totalChars);
	stats.promptTokensEstimate = promptTokens;

	// ---- v3 activation gate (off by default): P2 starts only once the session is long, by
	// prompt size or by user turns, so short tasks never pay a cache rebuild. Sticky once open.
	// User messages that start a task. Steering typed while the agent runs, and messages the agent
	// itself sent (IRC asides, agent-attributed prompts), continue the current task.
	const userIdx: number[] = [];
	messages.forEach((m, i) => {
		if (m.role === "user" && m.steering !== true && m.attribution !== "agent") userIdx.push(i);
	});
	const gated = config.activateAtPromptTokens > 0 || config.activateAtUserTurn > 0;
	if (gated && !state.activated) {
		const bySize = config.activateAtPromptTokens > 0 && promptTokens >= config.activateAtPromptTokens;
		const byTurn = config.activateAtUserTurn > 0 && userIdx.length >= config.activateAtUserTurn;
		if (bySize || byTurn) state.activated = true;
	}
	const gateOpen = !gated || state.activated === true;

	const searchProtect = config.searchProtectRecent > 0 ? config.searchProtectRecent : config.protectRecentAssistant;
	const evictionAllowed = !!archiver && gateOpen && nAssistant > Math.min(config.protectRecentAssistant, searchProtect);
	// Messages from this index on are protected (0 = everything is protected).
	const protectFrom = (n: number) => (evictionAllowed && nAssistant > n ? assistantPositions[nAssistant - n] : 0);
	const protectFromMsg = protectFrom(config.protectRecentAssistant);
	const searchProtectFromMsg = protectFrom(searchProtect);

	// ---- v3 issue boundary (off by default): once a later user message starts a new task,
	// bulky results and arguments of the earlier tasks need no aging; only the last
	// `boundaryProtectRecent` assistant turns before that message stay protected.
	const boundaryIdx = config.evictAtUserBoundary && userIdx.length > 1 ? userIdx[userIdx.length - 1] : -1;
	let boundaryProtectFromMsg = 0;
	if (evictionAllowed && boundaryIdx > 0) {
		const before = assistantPositions.filter(p => p < boundaryIdx);
		const k = Math.max(0, config.boundaryProtectRecent);
		boundaryProtectFromMsg = k === 0 ? boundaryIdx : before.length > k ? before[before.length - k] : (before[0] ?? 0);
	}
	const boundaryOK = (i: number) => boundaryIdx > 0 && i < boundaryProtectFromMsg;

	// ---- A view is outdated only when the same path was WRITTEN afterwards.
	// Re-reads do not count: a later read may be only a structural summary.
	const lastWriteOrd = new Map<string, number>();
	for (const c of calls.values()) {
		if (!WRITE_TOOLS.has(c.name)) continue;
		for (const p of touchedPaths(c.name, c.args)) lastWriteOrd.set(p, Math.max(lastWriteOrd.get(p) ?? -1, c.assistantIdx));
	}
	const writtenLater = (c: CallInfo): string | undefined => {
		if (!VIEW_TOOLS.has(c.name)) return undefined;
		const p = basePath(c.args.path);
		if (!p) return undefined;
		const w = lastWriteOrd.get(p);
		return w !== undefined && w > c.assistantIdx ? p : undefined;
	};

	// ---- Candidates: sizing only. Nothing is archived unless the checkpoint commits.
	const candidates: Candidate[] = [];
	if (evictionAllowed) {
		messages.forEach((m, i) => {
			const earlier = boundaryOK(i);
			if (!earlier && i >= Math.max(protectFromMsg, searchProtectFromMsg)) return;
			if (m.role === "toolResult" && typeof m.toolCallId === "string") {
				const key = `r:${m.toolCallId}`;
				if (state.decisions[key]) return;
				const text = allText(m.content);
				if (text === undefined || text.length < config.minResultChars) return;
				const c = calls.get(m.toolCallId);
				if (!c) return;
				const search = SEARCH_TOOLS.has(c.name);
				const regular = i < (search ? searchProtectFromMsg : protectFromMsg);
				if (!regular && !earlier) return;
				const written = regular ? writtenLater(c) : undefined;
				const age = nAssistant - 1 - c.assistantIdx;
				const ageLimit = search && config.searchAgeOutAfter > 0 ? config.searchAgeOutAfter : config.ageOutAfter;
				const aged = regular && ageLimit > 0 && age >= ageLimit;
				if (!written && !aged && !earlier) return;
				const p = basePath(c.args.path);
				const label = `${c.name}${p ? ` ${p}` : ""}`;
				const approxStub = 160;
				candidates.push({
					key,
					msgIdx: i,
					saved: text.length - approxStub,
					commit: archiver => {
						const stored = archiver.put(text, { tool: c.name, callId: c.id, kind: "result" });
						if (!stored) return undefined;
						const where = `exact text: read ${stored.path}:1-${stored.lines}`;
						const stub = written
							? `[stratum: earlier view of ${label} (${text.length} chars); ${written} was edited afterwards — re-read it for current content; ${where}]`
							: aged
								? `[stratum: aged ${label} result (${text.length} chars, ${age} steps old); ${where}]`
								: `[stratum: ${label} result from an earlier task (${text.length} chars); ${where}]`;
						return { kind: written ? "written-view" : aged ? "aged-result" : "earlier-task", chars: text.length, stub, archive: [stored.path] };
					},
				});
			} else if (m.role === "assistant" && Array.isArray(m.content)) {
				if (!earlier && i >= protectFromMsg) return;
				for (const b of m.content) {
					if (b.type !== "toolCall" || typeof b.id !== "string") continue;
					const key = `a:${b.id}`;
					if (state.decisions[key]) continue;
					const args = (b.arguments ?? {}) as Record<string, unknown>;
					const big = Object.entries(args).filter(([, v]) => typeof v === "string" && v.length >= config.minArgChars) as [string, string][];
					if (!big.length) continue;
					const saved = big.reduce((s, [, v]) => s + v.length - 200, 0);
					if (saved <= 0) continue;
					candidates.push({
						key,
						msgIdx: i,
						saved,
						commit: archiver => {
							const out: Record<string, unknown> = { ...args };
							const paths: string[] = [];
							for (const [k, v] of big) {
								const stored = archiver.put(v, { tool: b.name, callId: b.id, kind: "argument", field: k });
								if (!stored) return undefined;
								paths.push(stored.path);
								const first = v.split("\n", 1)[0].slice(0, 80);
								out[k] = `[stratum: ${v.length}-char argument elided after use (sha ${sha(v)}, began ${JSON.stringify(first)}); exact text: read ${stored.path}:1-${stored.lines}]`;
							}
							return { kind: "old-args", chars: big.reduce((n, [, v]) => n + v.length, 0), args: out, archive: paths };
						},
					});
				}
			}
		});
	}

	// ---- Checkpoint rule with a cache break-even over the affected suffix.
	// After a commit, everything from the first changed message onward (B tokens)
	// is re-read uncached once; the E evicted tokens are saved on each of the N
	// expected future calls. Commit only if N·E·p_cr > (B−E)·(p_in−p_cr).
	let committed = false;
	// Thinking in unprotected turns that a checkpoint would newly clear.
	const cutoffCandidate = evictionAllowed && config.stripReasoningAtCheckpoint ? Math.max(0, nAssistant - config.protectRecentAssistant) : 0;
	let reasoningSavable = 0;
	if (cutoffCandidate > currentCutoff) {
		for (let k = currentCutoff; k < cutoffCandidate; k++) {
			const m = messages[assistantPositions[k]];
			if (Array.isArray(m.content)) for (const b of m.content) if (b.type === "thinking") reasoningSavable += (b.thinking ?? "").length;
		}
	}
	if (candidates.length || reasoningSavable > 0) {
		const newSaved = candidates.reduce((a, c) => a + Math.max(0, c.saved), 0) + reasoningSavable;
		stats.newEvictableChars = newSaved;
		const firstReasoningIdx = reasoningSavable > 0 ? assistantPositions[currentCutoff] : Number.POSITIVE_INFINITY;
		const firstIdx = Math.min(firstReasoningIdx, ...candidates.map(c => c.msgIdx));
		const suffixChars = serialLen.slice(firstIdx).reduce((a, b) => a + b, 0);
		const scale = totalChars ? promptTokens / tok(totalChars) : 1; // calibrate estimate to reported tokens
		const E = tok(newSaved) * scale;
		const B = tok(suffixChars) * scale;
		stats.affectedSuffixTokens = Math.round(B);
		const N = Math.max(1, Math.floor(config.horizonFactor * nAssistant));
		const threshold = Math.max(config.checkpointMinTokens, config.checkpointMinFraction * promptTokens);
		const pays = N * E > Math.max(0, B - E) * (config.inputToCacheReadPriceRatio - 1);
		if (E >= threshold && pays && archiver) {
			for (const c of candidates) {
				const d = c.commit(archiver);
				if (d) state.decisions[c.key] = d;
				else stats.archiveFailures++;
			}
			if (stats.archiveFailures < candidates.length || reasoningSavable > 0) {
				state.checkpoints++;
				committed = true;
				if (reasoningSavable > 0) {
					state.reasoningCutoff = cutoffCandidate;
					state.reasoningAnchor = anchorOf(messages[assistantPositions[cutoffCandidate]]);
					currentCutoff = cutoffCandidate;
				}
			}
		}
	}

	// ---- Apply P1 (reasoning) and all sticky P2 decisions.
	const keepFrom = Math.max(currentCutoff, Number.isFinite(config.keepReasoningLast) ? nAssistant - config.keepReasoningLast : 0);
	let ord = -1;
	const out = messages.map(m => {
		if (m.role === "assistant" && Array.isArray(m.content)) {
			ord++;
			let changed = false;
			const blocks: Block[] = [];
			for (const b of m.content) {
				if (b.type === "thinking" && ord < keepFrom) {
					stats.reasoningCharsDropped += (b.thinking ?? "").length;
					changed = true;
					continue;
				}
				if (b.type === "toolCall" && typeof b.id === "string") {
					const d = state.decisions[`a:${b.id}`];
					if (d?.args) {
						stats.evictedArgChars += JSON.stringify(b.arguments ?? {}).length - JSON.stringify(d.args).length;
						blocks.push({ ...b, arguments: d.args });
						changed = true;
						continue;
					}
				}
				blocks.push(b);
			}
			if (changed && blocks.length === 0) blocks.push({ type: "text", text: "" });
			return changed ? { ...m, content: blocks } : m;
		}
		if (m.role === "toolResult" && typeof m.toolCallId === "string") {
			const d = state.decisions[`r:${m.toolCallId}`];
			if (d?.stub !== undefined && allText(m.content) !== undefined) {
				stats.evictedResultChars += (allText(m.content) ?? "").length - d.stub.length;
				return { ...m, content: [{ type: "text", text: d.stub }] };
			}
		}
		return m;
	});
	stats.decisions = Object.keys(state.decisions).length;
	return { messages: out, checkpointCommitted: committed, rebased, stats };
}

/** Drop decisions whose archive files are missing, so their content returns in full. */
export function validateState(state: WorkingSetState, exists: (path: string) => boolean): WorkingSetState {
	const decisions: Record<string, Decision> = {};
	for (const [k, d] of Object.entries(state.decisions ?? {})) {
		if (Array.isArray(d.archive) && d.archive.length && d.archive.every(exists)) decisions[k] = d;
	}
	return {
		version: 2,
		decisions,
		checkpoints: state.checkpoints ?? 0,
		reasoningCutoff: state.reasoningCutoff ?? 0,
		...(typeof state.reasoningAnchor === "string" ? { reasoningAnchor: state.reasoningAnchor } : {}),
		...(state.activated ? { activated: true } : {}),
	};
}
