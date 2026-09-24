import { describe, expect, test } from "bun:test";
import { DEFAULT_WS, describeConfig, readConfig, validateOverrides, VERSION } from "../config";
import { DEFAULT_CONFIG } from "../working-set";

describe("readConfig", () => {
	test("1.0 defaults: the screened working set; slimming, briefing, tail guard and issue boundary off", () => {
		const c = readConfig({});
		expect(c).toMatchObject({
			enabled: true, mode: "full", slim: false, parallel: true, card: true, testHint: true, specHits: true,
			briefing: false, tailGuard: undefined, allowRewrite: false, logBudget: 6000, archiveDir: undefined,
		});
		expect(c.ws).toEqual(DEFAULT_CONFIG);
		expect(c.ws.evictAtUserBoundary).toBe(false);
		expect(c.warnings).toEqual([]);
	});

	test("flags accept on/off spellings; anything else falls back to the default with a warning", () => {
		const c = readConfig({ STRATUM_CTX_SLIM: "1", STRATUM_CTX_CARD: "off", STRATUM_CTX_BRIEFING: "yes", STRATUM_CTX_TESTHINT: "maybe" });
		expect(c.slim).toBe(true);
		expect(c.card).toBe(false);
		expect(c.briefing).toBe(true);
		expect(c.testHint).toBe(true);
		expect(c.warnings).toEqual([expect.stringContaining("STRATUM_CTX_TESTHINT")]);
	});

	test("the master switch turns everything off", () => {
		expect(readConfig({ STRATUM_CTX: "off" }).enabled).toBe(false);
		expect(readConfig({ STRATUM_CTX: "1" }).enabled).toBe(true);
	});

	test("an unknown mode falls back to full with a warning; p1 makes checkpoints unreachable", () => {
		const bad = readConfig({ STRATUM_CTX_MODE: "ful" });
		expect(bad.mode).toBe("full");
		expect(bad.warnings[0]).toContain("STRATUM_CTX_MODE");
		const p1 = readConfig({ STRATUM_CTX_MODE: "P1" });
		expect(p1.mode).toBe("p1");
		expect(p1.ws.checkpointMinTokens).toBe(Number.POSITIVE_INFINITY);
	});

	test("tail guard stays off unless asked for; invalid values are reported", () => {
		expect(readConfig({ STRATUM_CTX_TAILGUARD: "1" }).tailGuard).toBe(3);
		expect(readConfig({ STRATUM_CTX_TAILGUARD: "5", STRATUM_CTX_TAILGUARD_MODE: "streak" })).toMatchObject({ tailGuard: 5, tailGuardMode: "streak" });
		const bad = readConfig({ STRATUM_CTX_TAILGUARD: "99" });
		expect(bad.tailGuard).toBeUndefined();
		expect(bad.warnings[0]).toContain("STRATUM_CTX_TAILGUARD");
	});

	test("the log budget must be a number above 500", () => {
		expect(readConfig({ STRATUM_CTX_LOG_BUDGET: "9000" }).logBudget).toBe(9000);
		const bad = readConfig({ STRATUM_CTX_LOG_BUDGET: "12" });
		expect(bad.logBudget).toBe(6000);
		expect(bad.warnings[0]).toContain("STRATUM_CTX_LOG_BUDGET");
	});
});

describe("STRATUM_CTX_CONFIG validation", () => {
	test("known keys with valid values are applied", () => {
		const c = readConfig({ STRATUM_CTX_CONFIG: JSON.stringify({ protectRecentAssistant: 6, evictAtUserBoundary: false }) });
		expect(c.ws.protectRecentAssistant).toBe(6);
		expect(c.ws.evictAtUserBoundary).toBe(false);
		expect(c.warnings).toEqual([]);
	});

	test("unknown keys, wrong types, negatives and bad JSON are ignored and reported", () => {
		const warnings: string[] = [];
		const ws = validateOverrides({ protectRecentAssistant: "6", minResultChars: -1, evictAtUserBoundary: 1, nope: 3, constructor: 1, toString: 2 }, DEFAULT_WS, warnings);
		expect(ws).toEqual(DEFAULT_WS);
		expect(warnings).toHaveLength(6);
		expect(validateOverrides({ protectRecentAssistant: 0 }, DEFAULT_WS, []).protectRecentAssistant).toBe(DEFAULT_WS.protectRecentAssistant);
		expect(readConfig({ STRATUM_CTX_CONFIG: "{not json" }).warnings[0]).toContain("not valid JSON");
		expect(readConfig({ STRATUM_CTX_CONFIG: "[1]" }).warnings[0]).toContain("not a JSON object");
	});

	test("null or \"Infinity\" means never where that is meaningful", () => {
		const c = readConfig({ STRATUM_CTX_CONFIG: JSON.stringify({ checkpointMinTokens: null, keepReasoningLast: "Infinity" }) });
		expect(c.ws.checkpointMinTokens).toBe(Number.POSITIVE_INFINITY);
		expect(c.ws.keepReasoningLast).toBe(Number.POSITIVE_INFINITY);
		const bad = readConfig({ STRATUM_CTX_CONFIG: JSON.stringify({ minArgChars: null }) });
		expect(bad.ws.minArgChars).toBe(DEFAULT_WS.minArgChars);
		expect(bad.warnings).toHaveLength(1);
	});

	test("a price ratio below 1 is clamped", () => {
		const c = readConfig({ STRATUM_CTX_CONFIG: JSON.stringify({ inputToCacheReadPriceRatio: 0.5 }) });
		expect(c.ws.inputToCacheReadPriceRatio).toBe(1);
		expect(c.warnings[0]).toContain("inputToCacheReadPriceRatio");
	});
});

test("a relative archive directory is reported", () => {
	expect(readConfig({ STRATUM_CTX_ARCHIVE_DIR: "tmp/ctx" }).warnings[0]).toContain("relative");
	expect(readConfig({ STRATUM_CTX_ARCHIVE_DIR: "/abs/ctx" }).warnings).toEqual([]);
});

test("describeConfig is JSON-safe and carries the version", () => {
	const record = describeConfig(readConfig({}));
	expect(record.version).toBe(VERSION);
	expect(JSON.parse(JSON.stringify(record)).ws.keepReasoningLast).toBe("Infinity");
});

test("counts must be whole numbers: fractional values are rejected", () => {
	const c = readConfig({ STRATUM_CTX_CONFIG: JSON.stringify({ protectRecentAssistant: 1.5, horizonFactor: 0.75 }) });
	expect(c.ws.protectRecentAssistant).toBe(DEFAULT_WS.protectRecentAssistant);
	expect(c.ws.horizonFactor).toBe(0.75);
	expect(c.warnings).toEqual([expect.stringContaining("whole number")]);
});
