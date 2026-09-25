// Configuration: one place that reads the environment, applies the 1.0 defaults and validates.
// Invalid values never throw; they fall back to the default and are reported as warnings in the
// telemetry `start` record.

import { budgetLimit } from "./budget";
import { type TailGuardMode, tailGuardThreshold } from "./tail-guard";
import { DEFAULT_CONFIG, type WorkingSetConfig } from "./working-set";

export const VERSION = "1.1.0";

export type Mode = "off" | "p1" | "p1p2" | "full";

export interface StratumConfig {
	/** Master switch (`STRATUM_CTX=off` disables every lever). */
	enabled: boolean;
	mode: Mode;
	slim: boolean;
	parallel: boolean;
	card: boolean;
	testHint: boolean;
	specHits: boolean;
	briefing: boolean;
	/** Turn budget per user task, or undefined when off. */
	budget: number | undefined;
	/** Tail-guard threshold K, or undefined when off (experimental; off by default). */
	tailGuard: number | undefined;
	tailGuardMode: TailGuardMode;
	allowRewrite: boolean;
	logBudget: number;
	archiveDir: string | undefined;
	ws: WorkingSetConfig;
	warnings: string[];
}

/**
 * The 1.0 working-set defaults are the screened v2 settings. The issue boundary stays an opt-in
 * (`{"evictAtUserBoundary": true}`): an extension cannot tell a new task from a follow-up on the
 * same task, and treating a follow-up as a new task would stub the task's own recent results.
 */
export const DEFAULT_WS: WorkingSetConfig = { ...DEFAULT_CONFIG };

const ON = /^(?:1|on|true|yes)$/i;
const OFF = /^(?:0|off|false|no)$/i;
const MODES: readonly Mode[] = ["off", "p1", "p1p2", "full"];

type Env = Record<string, string | undefined>;

function flag(env: Env, name: string, fallback: boolean, warnings: string[]): boolean {
	const raw = env[name]?.trim();
	if (!raw) return fallback;
	if (ON.test(raw)) return true;
	if (OFF.test(raw)) return false;
	warnings.push(`${name}=${JSON.stringify(raw)} is not on/off; using ${fallback ? "on" : "off"}`);
	return fallback;
}

/**
 * Validate `STRATUM_CTX_CONFIG` overrides against the working-set defaults: known keys only,
 * numbers finite and ≥ 0 (Infinity is allowed where it means "never"), booleans as booleans.
 */
export function validateOverrides(raw: unknown, base: WorkingSetConfig, warnings: string[]): WorkingSetConfig {
	const ws: WorkingSetConfig = { ...base };
	if (raw === undefined) return ws;
	if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
		warnings.push("STRATUM_CTX_CONFIG is not a JSON object; ignored");
		return ws;
	}
	const infinite = new Set<keyof WorkingSetConfig>(["keepReasoningLast", "checkpointMinTokens"]);
	// Counts of turns, messages or characters must be whole numbers: they index message lists.
	const integral = new Set<keyof WorkingSetConfig>(["keepReasoningLast", "protectRecentAssistant", "minResultChars", "minArgChars",
		"ageOutAfter", "searchProtectRecent", "searchAgeOutAfter", "activateAtUserTurn", "boundaryProtectRecent"]);
	for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
		if (!Object.hasOwn(base, key)) {
			warnings.push(`STRATUM_CTX_CONFIG: unknown key ${key}; ignored`);
			continue;
		}
		const k = key as keyof WorkingSetConfig;
		const expected = typeof base[k];
		if (expected === "boolean") {
			if (typeof value === "boolean") (ws as unknown as Record<string, unknown>)[k] = value;
			else warnings.push(`STRATUM_CTX_CONFIG: ${key} must be true or false; ignored`);
			continue;
		}
		// JSON has no Infinity: accept null or the string "Infinity" where "never" is meaningful.
		if (infinite.has(k) && (value === null || value === "Infinity")) {
			(ws as unknown as Record<string, unknown>)[k] = Number.POSITIVE_INFINITY;
			continue;
		}
		const min = k === "protectRecentAssistant" ? 1 : 0; // 0 would silently disable regular eviction
		if (typeof value === "number" && Number.isFinite(value) && value >= min && (!integral.has(k) || Number.isInteger(value))) {
			(ws as unknown as Record<string, unknown>)[k] = value;
		} else {
			warnings.push(`STRATUM_CTX_CONFIG: ${key} must be a finite ${integral.has(k) ? "whole number" : "number"} ≥ ${min}; ignored`);
		}
	}
	if (ws.inputToCacheReadPriceRatio < 1) {
		warnings.push("STRATUM_CTX_CONFIG: inputToCacheReadPriceRatio < 1 is not meaningful; using 1");
		ws.inputToCacheReadPriceRatio = 1;
	}
	return ws;
}

function archiveDirOf(env: Env, warnings: string[]): string | undefined {
	const dir = env.STRATUM_CTX_ARCHIVE_DIR?.trim();
	if (!dir) return undefined;
	if (!dir.startsWith("/")) warnings.push("STRATUM_CTX_ARCHIVE_DIR is relative; it is resolved against the session's working directory");
	return dir;
}

export function readConfig(env: Env = process.env): StratumConfig {
	const warnings: string[] = [];
	const enabled = flag(env, "STRATUM_CTX", true, warnings);
	let mode: Mode = "full";
	const rawMode = env.STRATUM_CTX_MODE?.trim().toLowerCase();
	if (rawMode) {
		if ((MODES as readonly string[]).includes(rawMode)) mode = rawMode as Mode;
		else warnings.push(`STRATUM_CTX_MODE=${JSON.stringify(env.STRATUM_CTX_MODE)} is not one of ${MODES.join(", ")}; using full`);
	}
	let overrides: unknown;
	if (env.STRATUM_CTX_CONFIG?.trim()) {
		try {
			overrides = JSON.parse(env.STRATUM_CTX_CONFIG);
		} catch {
			warnings.push("STRATUM_CTX_CONFIG is not valid JSON; ignored");
		}
	}
	const ws = validateOverrides(overrides, DEFAULT_WS, warnings);
	// p1 disables eviction by making checkpoints unreachable; reasoning control stays on.
	if (mode === "p1") ws.checkpointMinTokens = Number.POSITIVE_INFINITY;
	let logBudget = 6000;
	if (env.STRATUM_CTX_LOG_BUDGET?.trim()) {
		const n = Number(env.STRATUM_CTX_LOG_BUDGET);
		if (Number.isFinite(n) && n > 500) logBudget = n;
		else warnings.push("STRATUM_CTX_LOG_BUDGET must be a number > 500; using 6000");
	}
	const rawBudget = env.STRATUM_CTX_BUDGET?.trim();
	const budget = budgetLimit(rawBudget);
	if (rawBudget && !/^(?:0|1|on|off|true|false|yes|no)$/i.test(rawBudget) && String(budget) !== String(Number(rawBudget))) {
		warnings.push(`STRATUM_CTX_BUDGET=${JSON.stringify(rawBudget)} must be on/off or an integer 20–10000; using ${budget}`);
	}
	const rawGuard = env.STRATUM_CTX_TAILGUARD?.trim();
	const tailGuard = tailGuardThreshold(rawGuard);
	if (rawGuard && tailGuard === undefined && !OFF.test(rawGuard)) warnings.push("STRATUM_CTX_TAILGUARD must be on/off or an integer 2–20; using off");
	const rawGuardMode = env.STRATUM_CTX_TAILGUARD_MODE?.trim().toLowerCase();
	let tailGuardMode: TailGuardMode = "hybrid";
	if (rawGuardMode === "streak") tailGuardMode = "streak";
	else if (rawGuardMode && rawGuardMode !== "hybrid") warnings.push("STRATUM_CTX_TAILGUARD_MODE must be hybrid or streak; using hybrid");
	return {
		enabled,
		mode,
		// Off by default: slimming removes documentation of internal-URL schemes and read-tool inputs
		// it cannot prove absent from a general OMP setup. The screens ran it with a restricted tool set.
		slim: flag(env, "STRATUM_CTX_SLIM", false, warnings),
		parallel: flag(env, "STRATUM_CTX_PARALLEL", true, warnings),
		card: flag(env, "STRATUM_CTX_CARD", true, warnings),
		testHint: flag(env, "STRATUM_CTX_TESTHINT", true, warnings),
		specHits: flag(env, "STRATUM_CTX_SPECHITS", true, warnings),
		briefing: flag(env, "STRATUM_CTX_BRIEFING", false, warnings),
		budget,
		tailGuard,
		tailGuardMode,
		allowRewrite: flag(env, "STRATUM_CTX_ALLOW_REWRITE", false, warnings),
		logBudget,
		archiveDir: archiveDirOf(env, warnings),
		ws,
		warnings,
	};
}

/** The effective configuration as a plain record for the telemetry `start` line. */
export function describeConfig(c: StratumConfig): Record<string, unknown> {
	const ws: Record<string, unknown> = {};
	for (const [k, v] of Object.entries(c.ws)) ws[k] = typeof v === "number" && !Number.isFinite(v) ? "Infinity" : v;
	return {
		version: VERSION, enabled: c.enabled, mode: c.mode, slim: c.slim, parallel: c.parallel, card: c.card,
		testHint: c.testHint, specHits: c.specHits, briefing: c.briefing, budget: c.budget ?? "off", tailGuard: c.tailGuard ?? "off",
		tailGuardMode: c.tailGuardMode, allowRewrite: c.allowRewrite, logBudget: c.logBudget, ws,
	};
}
