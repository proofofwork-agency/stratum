// Stratum 1.0: a local context runtime for coding agents, as an oh-my-pi (OMP) extension.
//
//   before_agent_start      → repo card once per session; requirement hits for each task;
//                              batching nudge in the system prompt
//   context                 → working set: P1 reasoning control and P2 cache-aligned checkpoint
//                              eviction, including results of earlier tasks (deterministic, sticky)
//   before_provider_request → prefix slimming; cache-prefix telemetry (logging only)
//   tool_result             → P3 projection of oversized command output (archived for exact
//                              recovery with the native `read <path>:a-b`); test hints after edits;
//                              the turn budget's wrap-up note
//   tool_call               → the turn budget: once a task has used its turns, tool calls are blocked
//
// Every handler fails open: after any error the host's original data passes through unchanged.
// All state is per OMP session and is re-established when the session changes.
//
// Environment (1.0 defaults in brackets; flags accept on/off, 1/0, true/false, yes/no):
//   STRATUM_CTX               master switch [on]; off disables every lever
//   STRATUM_CTX_MODE          off | p1 | p1p2 | full [full]; history levers P1–P3
//   STRATUM_CTX_SLIM          prefix slimming [on]
//   STRATUM_CTX_PARALLEL      one-line nudge to batch independent read/search calls [on]
//   STRATUM_CTX_CARD          repo card: detected build/test commands, layout, requirement dirs [on]
//   STRATUM_CTX_TESTHINT      after an edit, name the tests that reference the edited module [on]
//   STRATUM_CTX_SPECHITS      per task, name requirement docs that mention its identifiers [on]
//   STRATUM_CTX_BRIEFING      lexical source briefing before the first call [off; experimental]
//   STRATUM_CTX_BUDGET        turn budget per user task: on (80), off, or an integer 20–10000 [off]
//   STRATUM_CTX_TAILGUARD     failing-tail note, on = K 3, or an integer 2–20 [off; experimental]
//   STRATUM_CTX_TAILGUARD_MODE hybrid | streak [hybrid]
//   STRATUM_CTX_ALLOW_REWRITE allow P1/P2 on append-only (Claude-family) models [off]
//   STRATUM_CTX_LOG_BUDGET    characters kept per projected command output [6000]
//   STRATUM_CTX_CONFIG        JSON overrides for the working-set config (validated)
//   STRATUM_CTX_ARCHIVE_DIR   archive, state and telemetry directory
//                             [<session artifacts>/stratum-ctx, else <cwd>/.stratum-ctx]

import { createHash } from "node:crypto";
import { appendFileSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join, resolve } from "node:path";
import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { Archive } from "./archive";
import { TurnBudget } from "./budget";
import { buildBriefing } from "./briefing";
import { describeConfig, readConfig } from "./config";
import { projectLog } from "./project-log";
import { buildRepoCard, findSpecDirs } from "./repo-card";
import { extractTerms, mergeTerms, type Term } from "./relevance";
import { slimPayload, slimSystemPrompt } from "./slim";
import { buildSpecHint } from "./spec-hits";
import { TailGuard } from "./tail-guard";
import { testHintFor } from "./test-hints";
import { normalizeOutput } from "./text";
import { applyWorkingSet, type Msg, newState, validateState, type WorkingSetState } from "./working-set";

export { VERSION } from "./config";

const PARALLEL_NUDGE =
	"Batch independent read, grep and glob calls into one response: they run in parallel and save round trips. Only sequence calls that depend on earlier results.";

/**
 * Providers whose newest models require append-only history (e.g. Anthropic preserved
 * thinking on Fable 5.1 / Opus 5.5: editing an earlier tool result invalidates thinking and can
 * 400). For those, history rewriting (P2 and the checkpoint reasoning cutoff) is disabled;
 * admission-time shaping stays on because it changes a message before its first send.
 */
export function appendOnlyModel(model: { id?: string; provider?: string } | undefined, allowRewrite = process.env.STRATUM_CTX_ALLOW_REWRITE === "1"): boolean {
	if (allowRewrite) return false;
	const id = `${model?.provider ?? ""}/${model?.id ?? ""}`.toLowerCase();
	return /anthropic|claude|fable|opus|sonnet|haiku/.test(id);
}

export function archiveReadback(toolName: string, input: Record<string, unknown>, dir: string): string | undefined {
	const root = dir.endsWith("/") ? dir : `${dir}/`;
	if (toolName === "read") {
		const path = input.path;
		return typeof path === "string" && path.startsWith(root) ? path : undefined;
	}
	if (toolName === "bash") {
		const command = input.command;
		if (typeof command !== "string" || !command.includes(root)) return undefined;
		return /(?:^|[;&|\s])(?:cat|sed|head|tail|awk|grep|rg|less|more)\s/.test(command) ? command : undefined;
	}
	return undefined;
}

export function newCheckpointDecisions(before: Record<string, unknown>, after: Record<string, { kind: string; chars?: number }>) {
	return Object.entries(after).filter(([id]) => !(id in before)).map(([id, decision]) =>
		({ id, kind: decision.kind, chars: decision.chars ?? null }));
}

function textOf(content: unknown): string {
	if (!Array.isArray(content)) return "";
	return content.map((b: { type?: string; text?: string }) => (b?.type === "text" ? (b.text ?? "") : "")).join("\n");
}

const CARD_MARK = "[stratum repo card";

/** Is this (agent or session-entry) message the hidden message that carries a repo card? */
export function isCardMessage(m: unknown): boolean {
	const msg = m as { customType?: string; content?: unknown } | undefined;
	if (msg?.customType !== "stratum-briefing") return false;
	const c = msg.content;
	const text = typeof c === "string" ? c : Array.isArray(c) ? c.map((b: { text?: string }) => b?.text ?? "").join("") : "";
	return text.includes(CARD_MARK);
}

function ensureGitExclude(cwd: string, entry: string) {
	try {
		const exclude = join(cwd, ".git", "info", "exclude");
		if (!existsSync(join(cwd, ".git"))) return;
		const current = existsSync(exclude) ? readFileSync(exclude, "utf8") : "";
		if (!current.split("\n").includes(entry)) {
			mkdirSync(join(cwd, ".git", "info"), { recursive: true });
			appendFileSync(exclude, `${current.endsWith("\n") || !current ? "" : "\n"}${entry}\n`);
		}
	} catch {
		// best effort
	}
}

interface HostContext {
	cwd: string;
	model?: unknown;
	sessionManager?: {
		getArtifactsDir?: () => string | undefined;
		getSessionId?: () => string;
		getHeader?: () => { parentSession?: string } | undefined;
		getBranch?: () => unknown[];
	};
}

/** Everything Stratum keeps for one OMP session. A session change starts a fresh one. */
interface SessionRuntime {
	key: string;
	archive: Archive;
	state: WorkingSetState;
	statePath: string;
	telemetryPath: string;
	objectiveTerms: Term[];
	/** A repo card is in this session's model context (seen in `context`, or in the resumed history). */
	cardSeen: boolean;
	/** A card was injected (used as the guard when no `context` handler runs, mode off). */
	carded: boolean;
	specDirs?: { dir: string; files: number }[];
	tailGuard: TailGuard;
	budget: TurnBudget;
	prevHashes: string[];
	requestIndex: number;
	hinted: Set<string>;
	slimReported: boolean;
}

export default function stratumContext(pi: ExtensionAPI) {
	const config = readConfig();
	if (!config.enabled) return;
	const { mode, ws, logBudget } = config;
	const tailGuardOn = config.tailGuard !== undefined;
	// "off" disables the history levers (P1–P3); the other levers are independent flags,
	// so each can be measured alone (ablation arms).
	if (mode === "off" && !config.slim && !config.briefing && !config.parallel && !config.card && !config.testHint && !config.specHits && !tailGuardOn
		&& config.budget === undefined) return;

	let current: SessionRuntime | undefined;
	// Runtimes of recently seen sessions, so switching A → B → A keeps A's in-memory state (its card
	// was already injected, its hinted files and task terms stay). Bounded; the oldest is dropped.
	const runtimes = new Map<string, SessionRuntime>();
	const MAX_RUNTIMES = 16;

	const log = (rt: SessionRuntime | undefined, record: Record<string, unknown>) => {
		if (!rt) return;
		try {
			mkdirSync(dirname(rt.telemetryPath), { recursive: true });
			appendFileSync(rt.telemetryPath, `${JSON.stringify({ t: Date.now(), mode, ...record })}\n`);
		} catch {
			// never break the host for telemetry
		}
	};

	const sessionKey = (ctx: HostContext): string => {
		try {
			return ctx.sessionManager?.getSessionId?.() || "session";
		} catch {
			return "session";
		}
	};

	/** The runtime of the context's session; created (and its saved decisions reloaded) on first use. */
	const session = (ctx: HostContext): SessionRuntime => {
		const key = sessionKey(ctx);
		if (current && current.key === key) return current;
		const known = runtimes.get(key);
		if (known) {
			runtimes.delete(key); // refresh its recency
			runtimes.set(key, known);
			current = known;
			return known;
		}
		let dir = config.archiveDir && !isAbsolute(config.archiveDir) ? resolve(ctx.cwd, config.archiveDir) : config.archiveDir;
		if (!dir) {
			let artifacts: string | undefined;
			try {
				artifacts = ctx.sessionManager?.getArtifactsDir?.();
			} catch {
				artifacts = undefined;
			}
			if (artifacts) dir = join(artifacts, "stratum-ctx");
			else {
				dir = join(ctx.cwd, ".stratum-ctx");
				ensureGitExclude(ctx.cwd, ".stratum-ctx/");
			}
		}
		const stateFile = (id: string) => join(dir, `state-${id.replace(/[^\w.-]/g, "_")}.json`);
		const statePath = stateFile(key);
		const load = (path: string) => {
			const loaded = JSON.parse(readFileSync(path, "utf8"));
			return loaded?.version === 2 && loaded.decisions ? validateState(loaded, existsSync) : undefined;
		};
		let state = newState();
		let inheritedFrom: string | undefined;
		let cardSeen = false;
		try {
			if (existsSync(statePath)) state = load(statePath) ?? newState();
			else {
				// A fork (`/fork`) keeps the transcript and the provider cache key under a new session id:
				// continue from the parent's decisions, so the first call after the fork is not a full
				// cache rebuild. The parent is known in memory, or its state file was copied along with
				// the session artifacts.
				const parent = ctx.sessionManager?.getHeader?.()?.parentSession;
				if (typeof parent === "string" && parent && !parent.includes("/")) {
					const known = runtimes.get(parent);
					if (known) {
						state = structuredClone(known.state);
						cardSeen = known.cardSeen;
						inheritedFrom = parent;
					} else if (existsSync(stateFile(parent))) {
						state = load(stateFile(parent)) ?? newState();
						inheritedFrom = parent;
					}
				}
			}
		} catch {
			state = newState();
		}
		try {
			// A resumed session already holds its card in the history.
			cardSeen ||= (ctx.sessionManager?.getBranch?.() ?? []).some(entry => {
				const e = entry as { type?: string; message?: unknown };
				return isCardMessage(e?.type === "message" ? e.message : e);
			});
		} catch {
			// best effort: without it a resumed session gets one more card
		}
		const previous = current?.key;
		current = {
			key,
			archive: new Archive(dir),
			state,
			statePath,
			telemetryPath: join(dir, "telemetry.jsonl"),
			objectiveTerms: [],
			cardSeen,
			carded: false,
			tailGuard: new TailGuard(config.tailGuard, config.tailGuardMode),
			budget: new TurnBudget(config.budget),
			prevHashes: [],
			requestIndex: 0,
			hinted: new Set(),
			slimReported: false,
		};
		runtimes.set(key, current);
		while (runtimes.size > MAX_RUNTIMES) runtimes.delete(runtimes.keys().next().value!);
		log(current, { kind: "start", ...describeConfig(config), session: key, ...(previous ? { previousSession: previous } : {}),
			...(inheritedFrom ? { inheritedFrom } : {}), restoredDecisions: Object.keys(state.decisions).length, cardSeen, warnings: config.warnings });
		return current;
	};

	pi.on("before_agent_start", async (event, ctx) => {
		try {
			const rt = session(ctx);
			rt.tailGuard.newIssue();
			rt.budget.newTask();
			const prompt = String(event.prompt ?? "");
			rt.objectiveTerms = mergeTerms(rt.objectiveTerms, extractTerms(prompt));
			const parts: string[] = [];
			// The card goes in until the model context shows it. OMP may emit this event again and
			// discard the earlier result (for example when MCP tools connect during the first prompt).
			const needCard = mode === "off" ? !rt.carded : !rt.cardSeen;
			if ((config.briefing || config.card) && needCard) {
				rt.carded = true;
				const t0 = Date.now();
				const intro: string[] = [];
				if (config.card) {
					const card = buildRepoCard(ctx.cwd);
					if (card) intro.push(card.text);
				}
				if (config.briefing) {
					const briefing = await buildBriefing(ctx.cwd, prompt);
					if (briefing) intro.push(briefing);
				}
				log(rt, { kind: "briefing", chars: intro.join("\n\n").length, card: config.card, lexical: config.briefing, ms: Date.now() - t0 });
				parts.push(...intro);
			}
			if (config.specHits) {
				const t0 = Date.now();
				rt.specDirs ??= findSpecDirs(ctx.cwd);
				if (rt.specDirs.length) {
					const hint = await buildSpecHint(ctx.cwd, prompt, rt.specDirs.map(d => d.dir), rt.specDirs.reduce((n, d) => n + d.files, 0));
					log(rt, { kind: "spechits", chars: hint?.length ?? 0, ms: Date.now() - t0 });
					if (hint) parts.push(hint);
				}
			}
			let result: { message?: { customType: string; display: boolean; content: string }; systemPrompt?: string[] } | undefined;
			const content = parts.join("\n\n");
			if (content) result = { message: { customType: "stratum-briefing", display: false, content } };
			if (config.parallel && Array.isArray(event.systemPrompt)) {
				// Deterministic one-line nudge: the prefix stays byte-identical on every call.
				result = { ...(result ?? {}), systemPrompt: [...event.systemPrompt, PARALLEL_NUDGE] };
			}
			if (result) return result;
		} catch {
			// fail open
		}
		return undefined;
	});

	if (mode !== "off") pi.on("context", (event, ctx) => {
		let rt: SessionRuntime | undefined;
		try {
			rt = session(ctx);
			// Before the model guard: append-only models skip the working set but still see the card.
			if (!rt.cardSeen && Array.isArray(event.messages)) rt.cardSeen = event.messages.some(isCardMessage);
			if (appendOnlyModel(ctx.model as { id?: string; provider?: string } | undefined, config.allowRewrite)) {
				log(rt, { kind: "context", skipped: "append-only model" });
				return undefined;
			}
			const before = JSON.stringify(rt.state);
			let result = applyWorkingSet(event.messages as unknown as Msg[], rt.state, ws, mode === "p1" ? undefined : rt.archive);
			if (result.checkpointCommitted || result.rebased) {
				let persisted = false;
				try {
					mkdirSync(dirname(rt.statePath), { recursive: true });
					const tmp = `${rt.statePath}.tmp-${process.pid}`;
					writeFileSync(tmp, JSON.stringify(rt.state));
					renameSync(tmp, rt.statePath); // atomic replace
					persisted = true;
				} catch {
					persisted = false;
				}
				if (!persisted && !result.checkpointCommitted) {
					// A re-based cutoff that could not be saved is re-derived after a restart.
					log(rt, { kind: "error", where: "persist", error: "re-based cutoff not persisted" });
				} else if (!persisted) {
					// Fail open: a restart could not reproduce this checkpoint, so do not take it.
					rt.state = JSON.parse(before);
					result = applyWorkingSet(event.messages as unknown as Msg[], rt.state, { ...ws, checkpointMinTokens: Number.POSITIVE_INFINITY }, rt.archive);
					log(rt, { kind: "error", where: "persist", error: "state not persisted; checkpoint rolled back" });
				}
			}
			const newDecisions = result.checkpointCommitted
				? newCheckpointDecisions(JSON.parse(before).decisions ?? {}, rt.state.decisions) : [];
			log(rt, { kind: "context", ...result.stats, committed: result.checkpointCommitted,
				...(result.checkpointCommitted ? { newDecisions } : {}), ...(result.rebased ? { rebased: true } : {}) });
			return { messages: result.messages as unknown as typeof event.messages };
		} catch (error) {
			log(rt, { kind: "error", where: "context", error: String(error) });
			return undefined;
		}
	});

	if (config.slim) {
		pi.on("before_provider_request", (event, ctx) => {
			let rt: SessionRuntime | undefined;
			try {
				rt = session(ctx);
				const body = event.payload as { tools?: unknown[]; messages?: { role?: string; content?: unknown }[]; system?: unknown };
				if (!body || typeof body !== "object") return undefined;
				const toolNames = new Set<string>(
					(Array.isArray(body.tools) ? body.tools : []).map((t: any) => String(t?.function?.name ?? t?.name ?? "")),
				);
				const asText = (c: unknown) => (typeof c === "string" ? c : Array.isArray(c) ? c.map((b: any) => (typeof b?.text === "string" ? b.text : "")).join("") : "");
				const systemTexts = Array.isArray(body.messages) ? body.messages.filter(m => m?.role === "system").map(m => asText(m.content)) : [];
				const topSystem = asText(body.system);
				const noSkills = ![...systemTexts, topSystem].some(t => t.includes("<skills>"));
				const sctx = { tools: toolNames, noSkills };
				let next: any = body;
				const toolSlim = slimPayload(body, sctx);
				if (toolSlim) next = toolSlim.payload;
				// System prompt: only plain-string contents are rewritten (block arrays pass through untouched).
				let sysBefore = 0;
				let sysAfter = 0;
				if (Array.isArray(next.messages)) {
					next = {
						...next,
						messages: next.messages.map((m: any) => {
							if (m?.role !== "system" || typeof m.content !== "string") return m;
							const r = slimSystemPrompt([m.content], sctx);
							sysBefore += r.report.before;
							sysAfter += r.report.after;
							return r.parts[0] === m.content ? m : { ...m, content: r.parts[0] };
						}),
					};
				}
				if (typeof next.system === "string") {
					const r = slimSystemPrompt([next.system], sctx);
					sysBefore += r.report.before;
					sysAfter += r.report.after;
					next = { ...next, system: r.parts[0] };
				}
				if (!rt.slimReported) {
					rt.slimReported = true;
					log(rt, { kind: "slim", tools: toolSlim?.report ?? null, system: { before: sysBefore, after: sysAfter } });
				}
				return next === body ? undefined : next;
			} catch (error) {
				log(rt, { kind: "error", where: "before_provider_request", error: String(error) });
				return undefined;
			}
		});
	}

	// Live cache-prefix telemetry (logging only; registered after slimming so it sees the sent
	// payload): where does each request first diverge from the previous one? Append-only history
	// diverges only at the new tail; a rewrite (checkpoint) shows up as an earlier divergence index.
	pi.on("before_provider_request", (event, ctx) => {
		try {
			const rt = session(ctx);
			rt.tailGuard.noteTurn();
			const body = event.payload as { messages?: unknown[]; system?: unknown; tools?: unknown };
			if (!body || typeof body !== "object" || !Array.isArray(body.messages)) return undefined;
			const hashes = body.messages.map(m => createHash("sha256").update(JSON.stringify(m)).digest("hex").slice(0, 16));
			const prefixHash = createHash("sha256").update(JSON.stringify([body.system ?? null, body.tools ?? null])).digest("hex").slice(0, 16);
			let firstDiff = 0;
			while (firstDiff < rt.prevHashes.length && firstDiff < hashes.length && rt.prevHashes[firstDiff] === hashes[firstDiff]) firstDiff++;
			log(rt, { kind: "prefix", request: rt.requestIndex++, messages: hashes.length, prevMessages: rt.prevHashes.length, firstDiff, appendOnly: firstDiff === rt.prevHashes.length, prefixHash });
			rt.prevHashes = hashes;
		} catch {
			// telemetry only
		}
		return undefined;
	});

	if (config.testHint) {
		pi.on("tool_result", async (event, ctx) => {
			let rt: SessionRuntime | undefined;
			try {
				if ((event.toolName !== "edit" && event.toolName !== "write") || event.isError) return undefined;
				rt = session(ctx);
				const input = (event.input ?? {}) as Record<string, unknown>;
				const paths = new Set<string>();
				if (typeof input.path === "string") paths.add(input.path);
				for (const v of Object.values(input)) {
					if (typeof v !== "string") continue;
					for (const m of v.matchAll(/^\[([^\]#\n]+)(?:#[0-9A-Fa-f]{2,8})?\]/gm)) paths.add(m[1]);
				}
				// Normalize to workspace-relative paths so proximity ranking works for absolute paths too.
				const cwd = ctx.cwd.endsWith("/") ? ctx.cwd : `${ctx.cwd}/`;
				// macOS: /tmp and /var are symlinks into /private; accept both spellings.
				const roots = [cwd, cwd.startsWith("/private/") ? cwd.slice("/private".length) : `/private${cwd}`];
				const rel = [...paths].map(p => {
					const root = roots.find(r => p.startsWith(r));
					return root ? p.slice(root.length) : p.replace(/^\.\//, "");
				});
				const fresh = rel.filter(p => !p.startsWith("/") && !rt!.hinted.has(p));
				if (!fresh.length) return undefined; // one hint per file per session keeps results small
				const t0 = Date.now();
				const { hint, unexamined } = await testHintFor(ctx.cwd, fresh);
				// Paths the time budget did not reach stay eligible for a hint on a later edit.
				for (const p of fresh) if (!unexamined.includes(p)) rt.hinted.add(p);
				if (!hint) return undefined;
				log(rt, { kind: "testhint", files: fresh.length, chars: hint.length, ms: Date.now() - t0, ...(unexamined.length ? { unexamined: unexamined.length } : {}) });
				return { content: [...event.content, { type: "text" as const, text: hint }] };
			} catch (error) {
				log(rt, { kind: "error", where: "testhint", error: String(error) });
				return undefined;
			}
		});
	}

	pi.on("tool_result", (event, ctx) => {
		try {
			if (event.toolName !== "read" && event.toolName !== "bash") return undefined;
			const rt = session(ctx);
			const access = archiveReadback(event.toolName, (event.input ?? {}) as Record<string, unknown>, rt.archive.dir);
			if (access) log(rt, { kind: "archive_readback", tool: event.toolName, access });
		} catch {
			// telemetry only
		}
		return undefined;
	});

	if (mode === "full" || tailGuardOn) pi.on("tool_result", (event, ctx) => {
		let rt: SessionRuntime | undefined;
		try {
			if (event.toolName !== "bash") return undefined;
			rt = session(ctx);
			const raw = textOf(event.content);
			const command = String((event.input as { command?: unknown })?.command ?? "");
			const exitCode = (event.details as { exitCode?: number } | undefined)?.exitCode;
			const observation = rt.tailGuard.observe(command, raw, exitCode);
			let content = event.content;
			if (mode === "full" && raw.length > logBudget) {
				const normalized = normalizeOutput(raw);
				if (normalized.length > logBudget) {
					const entry = rt.archive.put(normalized, { tool: "bash" });
					if (entry) {
						const projection = projectLog(normalized, {
							budget: logBudget,
							exitCode,
							terms: mergeTerms(rt.objectiveTerms, extractTerms(command)),
							recover: r => `read ${entry.path}:${r.start}-${r.end}`,
						});
						if (projection.elided) {
							const header = `[stratum: command output ${projection.totalLines} lines → ${projection.keptLines} shown; full output (ANSI/progress-normalized): read ${entry.path}]`;
							log(rt, { kind: "project", tool: "bash", charsIn: raw.length, charsOut: projection.text.length + header.length, linesIn: projection.totalLines, linesOut: projection.keptLines });
							content = [{ type: "text" as const, text: `${header}\n${projection.text}` }, ...event.content.filter(block => block.type !== "text")];
						}
					}
				}
			}
			if (observation.note) {
				log(rt, { kind: "tailguard", streak: observation.streak, names: observation.names.slice(0, 3) });
				content = [...content, { type: "text" as const, text: observation.note }];
			}
			return content === event.content ? undefined : { content };
		} catch (error) {
			log(rt, { kind: "error", where: "tool_result", error: String(error) });
			return undefined;
		}
	});

	if (config.budget !== undefined) {
		// One agent turn = one model call in the agent loop (turn_start), not counting provider
		// retries or side requests that go through before_provider_request.
		pi.on("turn_start", (_event, ctx) => {
			try {
				session(ctx).budget.noteTurn();
			} catch {
				// fail open
			}
			return undefined;
		});
		// Backstop: if the model keeps calling (blocked) tools after the limit, abort the run.
		pi.on("turn_end", (event, ctx) => {
			try {
				const rt = session(ctx);
				const message = (event as { message?: { content?: unknown } }).message;
				const calledTools = Array.isArray(message?.content) && message.content.some((b: { type?: string }) => b?.type === "toolCall");
				if (calledTools && rt.budget.noteDefiantTurn()) {
					log(rt, { kind: "budget", event: "abort", turns: rt.budget.turns, limit: rt.budget.limit });
					(ctx as { abort?: () => void }).abort?.();
				}
			} catch {
				// fail open
			}
			return undefined;
		});
		// Once a task has used its turns, every tool call is blocked; the host returns the reason to
		// the model as the tool's error, so the agent can only reply with its report.
		pi.on("tool_call", (_event, ctx) => {
			try {
				const rt = session(ctx);
				const reason = rt.budget.blockReason();
				if (!reason) return undefined;
				if (rt.budget.blocked === 1) log(rt, { kind: "budget", event: "block", turns: rt.budget.turns, limit: rt.budget.limit });
				return { block: true, reason };
			} catch {
				return undefined;
			}
		});
		// Ten turns before the limit: a one-time wrap-up note on the newest tool result (cache-safe),
		// registered last so projection and hints run first and the note stays at the end.
		pi.on("tool_result", (event, ctx) => {
			try {
				const rt = session(ctx);
				const note = rt.budget.warning();
				if (!note) return undefined;
				log(rt, { kind: "budget", event: "warn", turns: rt.budget.turns, limit: rt.budget.limit });
				return { content: [...(event.content ?? []), { type: "text" as const, text: note }] };
			} catch {
				return undefined;
			}
		});
	}
}
