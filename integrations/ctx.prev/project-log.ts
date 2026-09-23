// Language-agnostic projection of command output (tests, builds, installs,
// scripts). It keeps what informs the next action: failures, errors, file:line
// references into the workspace, summary counts, and the head and tail. It drops
// noise such as progress lines, passing-test chatter and repeated lines.
// Every omitted range stays recoverable by exact line numbers.

import { indexesToRanges, type LineRange, normalizeOutput, omittedRanges, shapeKey } from "./text";
import { scoreLines, type Term } from "./relevance";

export interface ProjectLogOptions {
	/** Soft character budget for the projected text (excluding the header). */
	budget: number;
	/** Relevance terms from the task, the assistant's intent and the command. */
	terms?: Term[];
	/** Exit code, if known. A non-zero code raises the weight of error lines. */
	exitCode?: number;
	/** Renders the recovery hint for an omitted 1-based inclusive range. */
	recover?: (range: LineRange) => string;
}

export interface Projection {
	text: string;
	/** Normalized full text that line numbers refer to (archive this). */
	normalized: string;
	totalLines: number;
	keptLines: number;
	elided: boolean;
}

const HEAD = 3;
const TAIL = 12;

const HARD_FAIL = /^(?:\s*(?:E\s{2,}|FAIL\b|FAILED\b|ERROR\b|ERR!|✗|✘|×|●|--- FAIL|panic:|fatal:|Traceback \(most recent call last\))|.*\bpanicked at\b|.*\berror(?:\[E\d+\]|\s+TS\d+|\s+CS\d+)?:|.*\bException\b|.*\bAssertionError\b)/;
const SOFT_FAIL = /\b(?:error|errors|failed|failure|failures|failing|fail|panic|exception|assert\w*|expected|received|actual|mismatch|undefined|cannot|can't|could not|unable|not found|no such|denied|refused|segfault|segmentation fault|abort(?:ed)?|fatal|timeout|timed out|unresolved|invalid|incompatible|traceback|stack trace)\b/i;
const ZERO_FAIL = /\b0\s+(?:failed|failures|errors?|failing)\b|\bno (?:errors|failures)\b|\bfailed:\s*0\b/i;
const SUMMARY = /(?:\b\d+\s+(?:passed|failed|skipped|pending|errors?|warnings?|tests?|suites?|examples?|assertions?)\b|\btest result:|^\s*Tests?:|^\s*Test Suites?:|\bRan \d+ tests?\b|^(?:OK|FAILED)\b|^\s*(?:PASS|FAIL)\s|^ok\s+\S+|Build (?:succeeded|FAILED)|\bFinished\b|\bDone in\b|Wall time:|exit (?:code|status)\s*\d+)/i;
const WARN = /\bwarn(?:ing)?s?\b/i;
const FILE_REF = /(?:^|[\s("'`])((?:[\w@.-]+\/)*[\w@.-]+\.[A-Za-z][\w]{0,7})(?::(\d+))(?::\d+)?/;
const DEP_PATH = /(?:node_modules|site-packages|dist-packages|\.cargo[\\/]registry|[\\/]go[\\/]pkg[\\/]mod|[\\/]vendor[\\/]|\/usr\/lib|\/nix\/store|<frozen |internal\/modules)/;
const NOISE = /^\s*(?:Downloading|Downloaded|Installing|Installed|Collecting|Requirement already satisfied|Using cached|Resolving|Resolved|Fetching|Fetched|Compiling|Checking|Building|Updating|Locking|Adding|Unpacking|Preparing|Progress|Processing|Linking|Extracting|npm (?:WARN|notice|http)|added \d+ packages|\d+%|[#=>\-.\s]{10,}$|\[[#=>\-. ]{5,}\])/i;
const PASSING = /^\s*(?:✓|√|✔|PASS\s|ok\s+\d|test [\w:]+ \.\.\. ok$|--- PASS|\S+ PASSED$|\.+$)/;

interface Scored {
	base: number;
	fail: boolean;
}

function classify(line: string, exitCode: number | undefined): Scored {
	if (!line.trim()) return { base: -1, fail: false };
	let base = 0;
	let fail = false;
	if (HARD_FAIL.test(line)) {
		base += 16;
		fail = true;
	} else if (SOFT_FAIL.test(line) && !ZERO_FAIL.test(line)) {
		base += exitCode && exitCode !== 0 ? 9 : 5;
		fail = true;
	}
	if (SUMMARY.test(line)) base += 8;
	if (WARN.test(line)) base += 1.5;
	const ref = FILE_REF.exec(line);
	if (ref) base += DEP_PATH.test(line) ? 0.5 : 4;
	if (NOISE.test(line)) base -= 4;
	if (PASSING.test(line)) base -= 3;
	return { base, fail };
}

/**
 * Project command output to roughly `budget` characters. Line numbers in
 * recovery hints refer to `normalized`, which callers archive verbatim.
 */
export function projectLog(raw: string, options: ProjectLogOptions): Projection {
	const normalized = normalizeOutput(raw);
	const lines = normalized.split("\n");
	const total = lines.length;
	if (normalized.length <= options.budget) {
		return { text: normalized, normalized, totalLines: total, keptLines: total, elided: false };
	}

	const relevance = scoreLines(lines, options.terms ?? []);
	const scored = lines.map(line => classify(line, options.exitCode));

	// Near-duplicate runs: keep the first two of each run and let the rest compete at a penalty.
	const shapes = lines.map(shapeKey);
	const runPenalty = new Float64Array(total);
	for (let i = 2; i < total; i++) {
		if (shapes[i] && shapes[i] === shapes[i - 1] && shapes[i] === shapes[i - 2]) runPenalty[i] = 6;
	}

	const keep = new Set<number>();
	let used = 0;
	const cost = (i: number) => lines[i].length + 1;
	const tryAdd = (i: number): boolean => {
		if (i < 0 || i >= total || keep.has(i)) return true;
		const c = cost(i);
		if (used + c > options.budget) return false;
		keep.add(i);
		used += c;
		return true;
	};

	// 1) Head and tail: they carry the invocation context and the final summary.
	for (let i = 0; i < Math.min(HEAD, total); i++) tryAdd(i);
	for (let i = Math.max(0, total - TAIL); i < total; i++) tryAdd(i);

	// 2) Signal lines in score order, each with a small context window.
	const order = lines
		.map((_, i) => ({ i, s: scored[i].base + relevance[i] - runPenalty[i] }))
		.filter(x => x.s > 0)
		.sort((a, b) => b.s - a.s || a.i - b.i);
	for (const { i } of order) {
		const hard = scored[i].fail && scored[i].base >= 16;
		const before = hard ? 1 : 1;
		const after = hard ? 6 : 2;
		if (!tryAdd(i)) continue;
		for (let j = i - before; j <= i + after; j++) {
			if (j === i) continue;
			// Context lines follow a failure block while they are non-noise.
			if (j > i && scored[j] && scored[j].base < -2) break;
			if (!tryAdd(j)) break;
		}
		if (used >= options.budget) break;
	}

	const keptRanges = indexesToRanges(keep);
	const gaps = omittedRanges(keptRanges, total);
	const recover = options.recover ?? ((r: LineRange) => `lines ${r.start}-${r.end}`);
	const out: string[] = [];
	let gapIdx = 0;
	for (const r of keptRanges) {
		while (gapIdx < gaps.length && gaps[gapIdx].end < r.start) {
			const g = gaps[gapIdx++];
			out.push(`… [${g.end - g.start + 1} lines omitted: ${recover(g)}]`);
		}
		for (let n = r.start; n <= r.end; n++) out.push(lines[n - 1]);
	}
	while (gapIdx < gaps.length) {
		const g = gaps[gapIdx++];
		out.push(`… [${g.end - g.start + 1} lines omitted: ${recover(g)}]`);
	}
	return { text: out.join("\n"), normalized, totalLines: total, keptLines: keep.size, elided: true };
}
