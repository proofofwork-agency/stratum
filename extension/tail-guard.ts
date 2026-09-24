// One-time, opt-in prompt after repeated test failures within one user issue.
// Pure state and parsing: no tool calls, filesystem access, or injected edits.

import { createHash } from "node:crypto";
import { projectLog } from "./project-log";

export interface TailGuardObservation {
	testRun: boolean;
	failed: boolean;
	streak: number;
	fired: boolean;
	names: string[];
	note?: string;
}

export type TailGuardMode = "hybrid" | "streak";

export function tailGuardMode(value: string | undefined): TailGuardMode {
	return value === "streak" ? "streak" : "hybrid";
}

const TEST_RUNNER = /^(?:(?:[A-Z_][A-Z0-9_]*=\S+|env|sudo|time|npx|bunx|uv\s+run|poetry\s+run)\s+)*(?:(?:python(?:3)?|\.venv\/bin\/python)\s+-m\s+)?(?:pytest|py\.test|vitest|jest|node\s+--test|bun\s+test|cargo\s+test|go\s+test|dotnet\s+test|npm\s+(?:run\s+)?test|pnpm\s+(?:run\s+)?test|yarn\s+(?:run\s+)?test|mvn(?:w)?\s+test|gradle(?:w)?\s+test|\.\/gradlew\s+test)\b/i;
const FAIL_SUMMARY = /(?:\b[1-9]\d*\s+(?:failed|failures|failing)\b|\b(?:Test Files|Test Suites|Tests):\s*\d+\s+failed\b|\btest result:\s*FAILED\b|^\s*Failed!\s+-\s*Failed:\s*[1-9]\d*)/im;
const EXIT_FAILURE = /Command exited with code\s+([1-9]\d*)\b|Process exited with code\s+([1-9]\d*)\b/i;

export function tailGuardThreshold(value: string | undefined): number | undefined {
	if (!value || /^(?:0|off|false)$/i.test(value.trim())) return undefined;
	if (/^(?:1|on|true)$/i.test(value.trim())) return 3;
	const n = Number(value);
	return Number.isSafeInteger(n) && n >= 2 && n <= 20 ? n : undefined;
}

export function isTestRun(command: string): boolean {
	return command.split(/&&|\|\||[;\n|]/).some(part => {
		const segment = part.trim().replace(/^\(+\s*/, "");
		return TEST_RUNNER.test(segment) || /^node\s+.*\/(?:vitest|jest)\/.*(?:cli|bin)\.js\b/i.test(segment);
	});
}

function commandScope(command: string): string {
	return command.split(/\s+(?:2>&1\s*)?\||\s*;/)[0].trim().replace(/\s+/g, " ");
}

function testPath(name: string): string | undefined {
	return /^([^\s>]+\.(?:py|ts|tsx|js|jsx|cs))(?:::|\s*>|$)/.exec(name)?.[1];
}

function coversName(command: string, name: string, priorCommand: string): boolean {
	const path = testPath(name);
	return Boolean(path && command.includes(path)) || commandScope(command) === commandScope(priorCommand);
}

function cleanName(name: string): string {
	return name.replace(/\x1b\[[\d;]*m/g, "").replace(/\s+[-–]\s+(?:AssertionError|Error):.*$/, "")
		.replace(/\s+\(\d+(?:\.\d+)?\s*m?s\)$/, "").trim().toLowerCase();
}

/** Common test-runner failure names; stable across timing and assertion text. */
export function failureNames(output: string): string[] {
	const names = new Set<string>();
	for (const line of output.split(/\r?\n/)) {
		let m: RegExpExecArray | null;
		if ((m = /^\s*FAILED\s+([^\s]+::[^\s]+|[^\s]+\.(?:py|ts|tsx|js|jsx))\b/.exec(line))) names.add(cleanName(m[1]));
		else if ((m = /^\s*FAIL\s+(.+?)(?:\s+\[.*)?$/.exec(line)) && !/^\d+\s/.test(m[1])) names.add(cleanName(m[1]));
		else if ((m = /^\s*(?:×|✖|❯|●)\s+(.+)$/.exec(line))) names.add(cleanName(m[1]));
		else if ((m = /^\s*not ok\s+\d+\s*-\s*(.+)$/.exec(line))) names.add(cleanName(m[1]));
		else if ((m = /^\s*test\s+(\S+)\s+\.\.\.\s+FAILED\s*$/.exec(line))) names.add(cleanName(m[1]));
		else if ((m = /^\s*--- FAIL:\s*(\S+)/.exec(line))) names.add(cleanName(m[1]));
		else if ((m = /^\s*Failed\s+(.+?)(?:\s+\[|\s*$)/.exec(line)) && !/^\d+\s*,/.test(m[1])) names.add(cleanName(m[1]));
	}
	return [...names].filter(name => name && !/^(?:failing tests?:?|failures?:?|tests?:?|test files?:?)$/.test(name)).sort();
}

function fallbackSignature(output: string): string | undefined {
	const projected = projectLog(output, { budget: 3000, exitCode: 1 }).text;
	const lines = projected.split("\n").filter(line =>
		/\b(?:failed|failure|assertion|expected|actual|received|panic|exception|error)\b|^\s*[E×✖●]/i.test(line)
		&& !/\b0\s+(?:failed|failures|errors)\b/i.test(line)
		&& !/^… \[\d+ lines omitted/.test(line)).map(line => line.trim()).slice(0, 16);
	if (!lines.length) return undefined;
	return `failure-${createHash("sha256").update(lines.join("\n")).digest("hex").slice(0, 12)}`;
}

function failed(output: string, exitCode?: number): boolean {
	if (FAIL_SUMMARY.test(output)) return true;
	if (failureNames(output).length) return true;
	if (exitCode !== undefined) return exitCode !== 0 && !/\b0\s+(?:failed|failures)\b/i.test(output);
	return EXIT_FAILURE.test(output) && !/\b0\s+(?:failed|failures)\b/i.test(output);
}

export class TailGuard {
	private prior = new Set<string>();
	private streak = 0;
	private noted = false;
	private turns = 0;
	private counts = new Map<string, { count: number; command: string }>();
	constructor(readonly threshold: number | undefined, readonly mode: TailGuardMode = "hybrid", readonly turnBudget = 40) {}

	noteTurn(): void {
		if (this.threshold) this.turns++;
	}

	newIssue(): void {
		this.prior.clear();
		this.streak = 0;
		this.noted = false;
		this.turns = 0;
		this.counts.clear();
	}

	observe(command: string, output: string, exitCode?: number): TailGuardObservation {
		if (!this.threshold || !isTestRun(command))
			return { testRun: false, failed: false, streak: this.streak, fired: false, names: [] };
		const names = failureNames(output);
		const isFailure = failed(output, exitCode);
		if (!isFailure) {
			this.prior.clear();
			this.streak = 0;
			if (this.mode === "hybrid")
				for (const [name, prior] of this.counts)
					if (coversName(command, name, prior.command)) this.counts.delete(name);
			return { testRun: true, failed: false, streak: 0, fired: false, names: [] };
		}
		if (this.mode === "hybrid") {
			for (const [name, prior] of this.counts)
				if (!names.includes(name) && coversName(command, name, prior.command)) this.counts.delete(name);
			let persistentName: string | undefined;
			for (const name of names) {
				const old = this.counts.get(name);
				const count = (old?.count ?? 0) + 1;
				this.counts.set(name, { count, command });
				if (count >= this.threshold && !persistentName) persistentName = name;
			}
			const budget = this.turns >= this.turnBudget;
			if (this.noted || (!persistentName && !budget))
				return { testRun: true, failed: true, streak: 0, fired: false, names };
			this.noted = true;
			const reason = persistentName
				? `the failing test ${persistentName} continued through ${this.threshold} runs`
				: `a test run is still failing after ${this.turns} turns`;
			const note = `[stratum: ${reason}. Before editing again: re-read the task statement; search the whole repository, including docs/, specs/ and tickets/, for the exact expected behaviour (error codes, messages, return values); check your assumptions against the failing assertion.]`;
			return { testRun: true, failed: true, streak: this.turns, fired: true, names, note };
		}
		if (!names.length) {
			const fallback = fallbackSignature(output);
			if (fallback) names.push(fallback);
		}
		if (!names.length) return { testRun: true, failed: true, streak: this.streak, fired: false, names };
		const next = new Set(names);
		const strictSubset = this.prior.size > next.size && [...next].every(n => this.prior.has(n));
		const unrelated = this.prior.size > 0 && ![...next].some(n => this.prior.has(n));
		this.streak = !this.prior.size || strictSubset || unrelated ? 1 : this.streak + 1;
		this.prior = next;
		if (this.noted || this.streak < this.threshold)
			return { testRun: true, failed: true, streak: this.streak, fired: false, names };
		this.noted = true;
		const display = names.slice(0, 3).join(", ");
		const note = `[stratum: the same failing tests (${display}) have failed ${this.streak} times in a row without progress. Before editing again: re-read the task statement; search the whole repository, including docs/, specs/ and tickets/, for the exact expected behaviour (error codes, messages, return values); check your assumptions against the failing assertion.]`;
		return { testRun: true, failed: true, streak: this.streak, fired: true, names, note };
	}
}
