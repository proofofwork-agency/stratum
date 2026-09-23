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

import { appendFileSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { Archive } from "./archive";
import { buildBriefing } from "./briefing";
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
	// "off" disables the history levers (P1-P3); slim/briefing are independent flags,
	// so each lever can be measured alone (ablation arms).
	if (mode === "off" && !slimOn && !briefingOn && !parallelOn) return;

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
			setup(ctx);
			const prompt = String(event.prompt ?? "");
			objectiveTerms = mergeTerms(objectiveTerms, extractTerms(prompt));
			let result: { message?: { customType: string; display: boolean; content: string }; systemPrompt?: string[] } | undefined;
			if (briefingOn && !briefed) {
				briefed = true;
				const t0 = Date.now();
				const briefing = buildBriefing(ctx.cwd, prompt);
				log({ kind: "briefing", chars: briefing?.length ?? 0, ms: Date.now() - t0 });
				if (briefing) result = { message: { customType: "stratum-briefing", display: false, content: briefing } };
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
			log({ kind: "context", ...result.stats, committed: result.checkpointCommitted });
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

	if (mode !== "full") return;

	pi.on("tool_result", (event, ctx) => {
		try {
			if (event.toolName !== "bash") return undefined;
			setup(ctx);
			const raw = textOf(event.content);
			if (raw.length <= logBudget) return undefined;
			const normalized = normalizeOutput(raw);
			if (normalized.length <= logBudget) return undefined;
			const entry = archive?.put(normalized, { tool: "bash" });
			if (!entry) return undefined; // cannot guarantee recovery → do not elide
			const command = String((event.input as { command?: unknown })?.command ?? "");
			const exitCode = (event.details as { exitCode?: number } | undefined)?.exitCode;
			const projection = projectLog(normalized, {
				budget: logBudget,
				exitCode,
				terms: mergeTerms(objectiveTerms, extractTerms(command)),
				recover: r => `read ${entry.path}:${r.start}-${r.end}`,
			});
			if (!projection.elided) return undefined;
			const header = `[stratum: command output ${projection.totalLines} lines → ${projection.keptLines} shown; full output (ANSI/progress-normalized): read ${entry.path}]`;
			log({ kind: "project", tool: "bash", charsIn: raw.length, charsOut: projection.text.length + header.length, linesIn: projection.totalLines, linesOut: projection.keptLines });
			const content = [
				{ type: "text" as const, text: `${header}\n${projection.text}` },
				...event.content.filter(block => block.type !== "text"),
			];
			return { content };
		} catch (error) {
			log({ kind: "error", where: "tool_result", error: String(error) });
			return undefined;
		}
	});
}
