// Language-agnostic text utilities for Stratum context projection.
// Pure functions only: no I/O, no host dependencies.

// CSI sequences, OSC sequences (BEL- or ST-terminated) and two-byte escapes.
const ANSI_RE = /\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]/g;

export function stripAnsi(text: string): string {
	return text.includes("\x1b") ? text.replace(ANSI_RE, "") : text;
}

/** Terminal semantics for carriage returns: only the text after the last `\r` stays visible. */
export function collapseCarriageReturn(line: string): string {
	const trimmed = line.endsWith("\r") ? line.slice(0, -1) : line; // CRLF line ending
	const i = trimmed.lastIndexOf("\r");
	return i >= 0 ? trimmed.slice(i + 1) : trimmed;
}

/**
 * Normalize raw command output into what a human would see on a terminal:
 * no ANSI styling, progress-bar rewrites collapsed, no trailing whitespace,
 * and no trailing blank lines.
 */
export function normalizeOutput(raw: string): string {
	const lines = stripAnsi(raw).split("\n").map(line => collapseCarriageReturn(line).replace(/[ \t]+$/, ""));
	while (lines.length > 1 && lines[lines.length - 1] === "") lines.pop();
	return lines.join("\n");
}

/** Cheap, deterministic token estimate for budgeting only. Never reported as a measurement. */
export function estimateTokens(text: string): number {
	return Math.ceil(text.length / 3.6);
}

/** Collapse digits, hex runs and whitespace so near-identical lines compare equal. */
export function shapeKey(line: string): string {
	return line
		.replace(/0x[0-9a-f]+/gi, "#")
		.replace(/[0-9a-f]{8,}/gi, "#")
		.replace(/\d+(\.\d+)?/g, "#")
		.replace(/\s+/g, " ")
		.trim();
}

export interface LineRange {
	start: number; // 1-based, inclusive
	end: number; // 1-based, inclusive
}

/** Merge sorted-or-unsorted 0-based index sets into contiguous 1-based ranges. */
export function indexesToRanges(indexes: Iterable<number>): LineRange[] {
	const sorted = [...new Set(indexes)].sort((a, b) => a - b);
	const ranges: LineRange[] = [];
	for (const i of sorted) {
		const last = ranges[ranges.length - 1];
		if (last && i + 1 === last.end + 1) last.end = i + 1;
		else ranges.push({ start: i + 1, end: i + 1 });
	}
	return ranges;
}

/** Complement of kept ranges within [1, total]. */
export function omittedRanges(kept: LineRange[], total: number): LineRange[] {
	const out: LineRange[] = [];
	let next = 1;
	for (const r of [...kept].sort((a, b) => a.start - b.start)) {
		if (r.start > next) out.push({ start: next, end: r.start - 1 });
		next = Math.max(next, r.end + 1);
	}
	if (next <= total) out.push({ start: next, end: total });
	return out;
}
