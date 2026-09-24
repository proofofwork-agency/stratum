// Stratum context runtime v2: OMP extension entry point.
//
//   context      → working-set manager (P1 reasoning replay control,
//                  P2 cache-aligned checkpoint eviction). Per-call, deterministic, sticky.
//   tool_result  → admission projection of oversized command output (P3), archived
//                  for exact recovery through the native `read <path>:a-b`.
//
// It fails open everywhere: any error leaves the host's original data untouched.
//
// Environment:
//   STRATUM_CTX_MODE          off | p1 | p1p2 | full (default full)
//   STRATUM_CTX_CONFIG        JSON overrides for WorkingSetConfig
//   STRATUM_CTX_LOG_BUDGET    character budget for projected command output (default 6000)
//   STRATUM_CTX_ARCHIVE_DIR   archive directory (default <session artifacts>/stratum-ctx or <cwd>/.stratum-ctx)
//   STRATUM_CTX_BRIEFING      1 = inject a local lexical briefing before the first model call (default off)
//   STRATUM_CTX_SLIM          1 = conservative prefix slimming in before_provider_request (default off)
//   STRATUM_CTX_PARALLEL      1 = one-line system-prompt nudge to batch independent read/search calls (default off)
//   STRATUM_CTX_CARD          1 = inject a repo card (detected build/test commands + layout) once (default off)
//   STRATUM_CTX_TESTHINT      1 = after a successful edit/write, append the test files that reference the
//                             edited module (local ripgrep), steering toward targeted tests (default off)
//   STRATUM_CTX_TAILGUARD     off/0 = disabled (default); on/1 = K=3; integer 2–20 sets K
//   STRATUM_CTX_TAILGUARD_MODE hybrid = per-name persistence OR turn 40 (default when enabled);
//                             streak = original consecutive-run rule
//   STRATUM_CTX_ALLOW_REWRITE 1 = allow history rewriting (P2) even on append-only models (default off)

import { createHash } from "node:crypto";
import { appendFileSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { Archive } from "./archive";
import { buildBriefing } from "./briefing";
import { buildRepoCard } from "./repo-card";
import { testHint } from "./test-hints";
import { TailGuard, tailGuardMode, tailGuardThreshold } from "./tail-guard";
import { slimPayload, slimSystemPrompt } from "./slim";
import { projectLog } from "./project-log";
import { extractTerms, mergeTerms, type Term } from "./relevance";
import { normalizeOutput } from "./text";
import { applyWorkingSet, DEFAULT_CONFIG, type Msg, newState, validateState, type WorkingSetConfig, type WorkingSetState } from "./working-set";

type Mode = "off" | "p1" | "p1p2" | "full";

const PARALLEL_NUDGE =
	"Batch independent read, grep and glob calls into one response: they run in parallel and save round trips. Only sequence calls that depend on earlier results.";

function readConfig(): { mode: Mode; ws: WorkingSetConfig; logBudget: number } {
	const mode = (process.env.STRATUM_CTX_MODE ?? "full") as Mode;
	let overrides: Partial<WorkingSetConfig> = {};
	try {
		if (process.env.STRATUM_CTX_CONFIG) overrides = JSON.parse(process.env.STRATUM_CTX_CONFIG);
	} catch {
		overrides = {};
	}
	const ws = { ...DEFAULT_CONFIG, ...overrides };
	// p1 disables eviction by making checkpoints unreachable; reasoning control stays on.
	if (mode === "p1") ws.checkpointMinTokens = Number.POSITIVE_INFINITY;
	const logBudget = Number(process.env.STRATUM_CTX_LOG_BUDGET ?? 6000);
	return { mode, ws, logBudget: Number.isFinite(logBudget) && logBudget > 500 ? logBudget : 6000 };
}

/**
 * Providers whose newest models require append-only history (e.g. Anthropic preserved
 * thinking on Fable 5.1 / Opus 5.5: editing an earlier tool result invalidates thinking and can
 * 400). For those, history rewriting (P2 and the checkpoint reasoning cutoff) is disabled;
 * admission-time shaping stays on because it changes a message before its first send.
 */
export function appendOnlyModel(model: { id?: string; provider?: string } | undefined): boolean {
	if (process.env.STRATUM_CTX_ALLOW_REWRITE === "1") return false;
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

export default function stratumContext(pi: ExtensionAPI) {
	const { mode, ws, logBudget } = readConfig();
	const slimOn = process.env.STRATUM_CTX_SLIM === "1";
	const briefingOn = process.env.STRATUM_CTX_BRIEFING === "1";
	const parallelOn = process.env.STRATUM_CTX_PARALLEL === "1";
	const cardOn = process.env.STRATUM_CTX_CARD === "1";
	const testHintOn = process.env.STRATUM_CTX_TESTHINT === "1";
	const tailGuard = new TailGuard(tailGuardThreshold(process.env.STRATUM_CTX_TAILGUARD), tailGuardMode(process.env.STRATUM_CTX_TAILGUARD_MODE));
	const tailGuardOn = tailGuard.threshold !== undefined;
	// "off" disables the history levers (P1-P3); slim/briefing are independent flags,
	// so each lever can be measured alone (ablation arms).
	if (mode === "off" && !slimOn && !briefingOn && !parallelOn && !cardOn && !testHintOn && !tailGuardOn) return;

	let archive: Archive | undefined;
	let state: WorkingSetState = newState();
	let statePath: string | undefined;
	let telemetryPath: string | undefined;
	let objectiveTerms: Term[] = [];

	const setup = (ctx: { cwd: string; sessionManager?: { getArtifactsDir?: () => string | undefined; getSessionId?: () => string } }) => {
		if (archive) return;
		let dir = process.env.STRATUM_CTX_ARCHIVE_DIR;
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
		archive = new Archive(dir);
		let sessionId = "session";
		try {
			sessionId = ctx.sessionManager?.getSessionId?.() ?? "session";
		} catch {
			sessionId = "session";
		}
		statePath = join(dir, `state-${sessionId.replace(/[^\w.-]/g, "_")}.json`);
		telemetryPath = join(dir, "telemetry.jsonl");
		try {
			if (existsSync(statePath)) {
				const loaded = JSON.parse(readFileSync(statePath, "utf8"));
				if (loaded?.version === 2 && loaded.decisions) state = validateState(loaded, existsSync);
			}
		} catch {
			state = newState();
		}
	};

	const log = (record: Record<string, unknown>) => {
		if (!telemetryPath) return;
		try {
			mkdirSync(join(telemetryPath, ".."), { recursive: true });
			appendFileSync(telemetryPath, `${JSON.stringify({ t: Date.now(), mode, ...record })}\n`);
		} catch {
			// never break the host for telemetry
		}
	};

	let briefed = false;
	pi.on("before_agent_start", (event, ctx) => {
		try {
			tailGuard.newIssue();
			setup(ctx);
			const prompt = String(event.prompt ?? "");
			objectiveTerms = mergeTerms(objectiveTerms, extractTerms(prompt));
			let result: { message?: { customType: string; display: boolean; content: string }; systemPrompt?: string[] } | undefined;
			if ((briefingOn || cardOn) && !briefed) {
				briefed = true;
				const t0 = Date.now();
				const parts: string[] = [];
				if (cardOn) {
					const card = buildRepoCard(ctx.cwd);
					if (card) parts.push(card.text);
				}
				if (briefingOn) {
					const briefing = buildBriefing(ctx.cwd, prompt);
					if (briefing) parts.push(briefing);
				}
				const content = parts.join("\n\n");
				log({ kind: "briefing", chars: content.length, card: cardOn, lexical: briefingOn, ms: Date.now() - t0 });
				if (content) result = { message: { customType: "stratum-briefing", display: false, content } };
			}
			if (parallelOn && Array.isArray(event.systemPrompt)) {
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
		try {
			setup(ctx);
			if (appendOnlyModel(ctx.model as { id?: string; provider?: string } | undefined)) {
				log({ kind: "context", skipped: "append-only model" });
				return undefined;
			}
			const before = JSON.stringify(state);
			let result = applyWorkingSet(event.messages as unknown as Msg[], state, ws, mode === "p1" ? undefined : archive);
			if (result.checkpointCommitted) {
				let persisted = false;
				if (statePath) {
					try {
						const tmp = `${statePath}.tmp-${process.pid}`;
						writeFileSync(tmp, JSON.stringify(state));
						renameSync(tmp, statePath); // atomic replace
						persisted = true;
					} catch {
						persisted = false;
					}
				}
				if (!persisted) {
					// Fail open: a restart could not reproduce this checkpoint, so do not take it.
					state = JSON.parse(before);
					result = applyWorkingSet(event.messages as unknown as Msg[], state, { ...ws, checkpointMinTokens: Number.POSITIVE_INFINITY }, archive);
					log({ kind: "error", where: "persist", error: "state not persisted; checkpoint rolled back" });
				}
			}
			const newDecisions = result.checkpointCommitted
				? newCheckpointDecisions(JSON.parse(before).decisions ?? {}, state.decisions) : [];
			log({ kind: "context", ...result.stats, committed: result.checkpointCommitted,
				...(result.checkpointCommitted ? { newDecisions } : {}) });
			return { messages: result.messages as unknown as typeof event.messages };
		} catch (error) {
			log({ kind: "error", where: "context", error: String(error) });
			return undefined;
		}
	});

	if (slimOn) {
		let reported = false;
		pi.on("before_provider_request", (event, ctx) => {
			try {
				setup(ctx);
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
				if (!reported) {
					reported = true;
					log({ kind: "slim", tools: toolSlim?.report ?? null, system: { before: sysBefore, after: sysAfter } });
				}
				return next === body ? undefined : next;
			} catch (error) {
				log({ kind: "error", where: "before_provider_request", error: String(error) });
				return undefined;
			}
		});
	}

	// Live cache-prefix telemetry (logging only; registered after slimming so it sees the sent payload): where does each request first diverge
	// from the previous one? Append-only history diverges only at the new tail; a rewrite
	// (checkpoint) shows up as an earlier divergence index. No behavioural effect.
	let prevHashes: string[] = [];
	let requestIndex = 0;
	pi.on("before_provider_request", (event, ctx) => {
		try {
			tailGuard.noteTurn();
			setup(ctx);
			const body = event.payload as { messages?: unknown[]; system?: unknown; tools?: unknown };
			if (!body || typeof body !== "object" || !Array.isArray(body.messages)) return undefined;
			const hashes = body.messages.map(m => createHash("sha256").update(JSON.stringify(m)).digest("hex").slice(0, 16));
			const prefixHash = createHash("sha256").update(JSON.stringify([body.system ?? null, body.tools ?? null])).digest("hex").slice(0, 16);
			let firstDiff = 0;
			while (firstDiff < prevHashes.length && firstDiff < hashes.length && prevHashes[firstDiff] === hashes[firstDiff]) firstDiff++;
			log({ kind: "prefix", request: requestIndex++, messages: hashes.length, prevMessages: prevHashes.length, firstDiff, appendOnly: firstDiff === prevHashes.length, prefixHash });
			prevHashes = hashes;
		} catch {
			// telemetry only
		}
		return undefined;
	});

	if (testHintOn) {
		const hinted = new Set<string>();
		pi.on("tool_result", (event, ctx) => {
			try {
				if ((event.toolName !== "edit" && event.toolName !== "write") || event.isError) return undefined;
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
				const fresh = rel.filter(p => !p.startsWith("/") && !hinted.has(p));
				if (!fresh.length) return undefined; // one hint per file per session keeps results small
				const hint = testHint(ctx.cwd, fresh);
				for (const p of fresh) hinted.add(p);
				if (!hint) return undefined;
				setup(ctx);
				log({ kind: "testhint", files: fresh.length, chars: hint.length });
				return { content: [...event.content, { type: "text" as const, text: hint }] };
			} catch (error) {
				log({ kind: "error", where: "testhint", error: String(error) });
				return undefined;
			}
		});
	}

	pi.on("tool_result", (event, ctx) => {
		try {
			if (event.toolName !== "read" && event.toolName !== "bash") return undefined;
			setup(ctx);
			const access = archive && archiveReadback(event.toolName, (event.input ?? {}) as Record<string, unknown>, archive.dir);
			if (access) log({ kind: "archive_readback", tool: event.toolName, access });
		} catch {
			// telemetry only
		}
		return undefined;
	});

	if (mode !== "full" && !tailGuardOn) return;

	pi.on("tool_result", (event, ctx) => {
		try {
			if (event.toolName !== "bash") return undefined;
			setup(ctx);
			const raw = textOf(event.content);
			const command = String((event.input as { command?: unknown })?.command ?? "");
			const exitCode = (event.details as { exitCode?: number } | undefined)?.exitCode;
			const observation = tailGuard.observe(command, raw, exitCode);
			let content = event.content;
			if (mode === "full" && raw.length > logBudget) {
				const normalized = normalizeOutput(raw);
				if (normalized.length > logBudget) {
					const entry = archive?.put(normalized, { tool: "bash" });
					if (entry) {
						const projection = projectLog(normalized, {
							budget: logBudget,
							exitCode,
							terms: mergeTerms(objectiveTerms, extractTerms(command)),
							recover: r => `read ${entry.path}:${r.start}-${r.end}`,
						});
						if (projection.elided) {
							const header = `[stratum: command output ${projection.totalLines} lines → ${projection.keptLines} shown; full output (ANSI/progress-normalized): read ${entry.path}]`;
							log({ kind: "project", tool: "bash", charsIn: raw.length, charsOut: projection.text.length + header.length, linesIn: projection.totalLines, linesOut: projection.keptLines });
							content = [{ type: "text" as const, text: `${header}\n${projection.text}` }, ...event.content.filter(block => block.type !== "text")];
						}
					}
				}
			}
			if (observation.note) {
				log({ kind: "tailguard", streak: observation.streak, names: observation.names.slice(0, 3) });
				content = [...content, { type: "text" as const, text: observation.note }];
			}
			return content === event.content ? undefined : { content };
		} catch (error) {
			log({ kind: "error", where: "tool_result", error: String(error) });
			return undefined;
		}
	});
}
