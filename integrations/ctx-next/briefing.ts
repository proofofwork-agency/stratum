// Local task briefing: language-agnostic lexical localisation done before the
// first model call, so the model can skip broad exploratory searches.
//
// Identifiers, quoted strings and file names are extracted from the task text
// and searched with ripgrep (fixed strings, no parsing). Files are ranked with
// an IDF-weighted score, and the top matches are rendered as a compact list of
// `path:line: text`. The briefing is advisory: it says it is unverified, and
// the model is expected to read before editing.

import { spawnSync } from "node:child_process";
import { extractTerms, type Term } from "./relevance";

export interface Hit {
	path: string;
	line: number;
	text: string;
}

export interface BriefingOptions {
	maxFiles: number;
	maxLinesPerFile: number;
	maxChars: number;
}

export const DEFAULT_BRIEFING: BriefingOptions = { maxFiles: 5, maxLinesPerFile: 3, maxChars: 1600 };

/**
 * Terms worth searching for: code-like identifiers, quoted strings and file names.
 * Tasks written in plain prose get a fallback of their longest distinctive words,
 * so they still receive a briefing; IDF ranking downweights common ones.
 */
/** Identifier- or path-like tokens only: no code fragments with spaces or punctuation. */
const CLEAN_TERM = /^[A-Za-z_$][\w$]*(?:(?:\.|::|\/|-)[A-Za-z_$][\w$]*)*(?:\.[A-Za-z0-9]{1,6})?$/;

export function briefingTerms(task: string, limit = 12): Term[] {
	const all = extractTerms(task).filter(t => CLEAN_TERM.test(t.value));
	const strong = all.filter(t => t.weight >= 5 && t.value.length >= 4);
	if (strong.length >= 3) return strong.slice(0, limit);
	const prose = all
		.filter(t => t.weight < 5 && t.value.length >= 6 && /^[A-Za-z][\w-]*$/.test(t.value))
		.sort((a, b) => b.value.length - a.value.length || a.value.localeCompare(b.value))
		.slice(0, 4)
		.map(t => ({ value: t.value, weight: 2 }));
	return [...strong, ...prose].slice(0, limit);
}

/** Parse `rg --no-heading --line-number` output (`path:line:text`). */
export function parseRg(out: string): Hit[] {
	const hits: Hit[] = [];
	for (const raw of out.split("\n")) {
		const m = /^(.+?):(\d+):(.*)$/.exec(raw);
		if (m) hits.push({ path: m[1].replace(/^\.\//, ""), line: Number(m[2]), text: m[3] });
	}
	return hits;
}

/** Rank files by IDF-weighted term evidence and render the briefing. Pure. */
export function renderBriefing(hits: Hit[], terms: Term[], options: BriefingOptions = DEFAULT_BRIEFING): string | undefined {
	if (!hits.length || !terms.length) return undefined;
	const files = new Map<string, { hits: Hit[]; termHits: Map<string, number> }>();
	for (const h of hits) {
		let f = files.get(h.path);
		if (!f) files.set(h.path, (f = { hits: [], termHits: new Map() }));
		f.hits.push(h);
		for (const t of terms) if (h.text.includes(t.value)) f.termHits.set(t.value, (f.termHits.get(t.value) ?? 0) + 1);
	}
	const df = new Map<string, number>();
	for (const f of files.values()) for (const t of f.termHits.keys()) df.set(t, (df.get(t) ?? 0) + 1);
	const nFiles = files.size;
	const weight = new Map(terms.map(t => [t.value, t.weight]));
	const scored = [...files.entries()].map(([path, f]) => {
		let score = 0;
		for (const [t, n] of f.termHits) score += (weight.get(t) ?? 1) * Math.log(1 + nFiles / (df.get(t) ?? 1)) * (1 + Math.log(n));
		for (const t of terms) if (/\.[A-Za-z0-9]{1,6}$/.test(t.value) && path.endsWith(t.value)) score += 2 * (weight.get(t.value) ?? 1);
		// Distinct terms matter more than repetition: reward coverage.
		score *= 1 + 0.5 * (f.termHits.size - 1);
		score *= pathPrior(path);
		return { path, f, score };
	});
	scored.sort((a, b) => b.score - a.score || a.path.localeCompare(b.path));
	const top = scored[0]?.score ?? 0;
	const lines: string[] = [
		"[stratum briefing: locations matching terms from the task (local lexical search) — starting points]",
	];
	let used = lines[0].length;
	// Only files with evidence comparable to the best one: avoids lists of incidental mentions.
	for (const { path, f } of scored.filter(s => s.score >= 0.3 * top).slice(0, options.maxFiles)) {
		// Greedy coverage: each next line adds the most not-yet-shown term weight.
		const covered = new Set<string>();
		const pool = [...f.hits];
		const best: { h: Hit }[] = [];
		while (best.length < options.maxLinesPerFile && pool.length) {
			let bi = 0;
			let bs = -1;
			pool.forEach((h, i) => {
				let s = 0;
				for (const t of terms) if (h.text.includes(t.value)) s += (weight.get(t.value) ?? 1) * (covered.has(t.value) ? 0.1 : 1);
				if (s > bs || (s === bs && h.line < pool[bi].line)) {
					bs = s;
					bi = i;
				}
			});
			const [h] = pool.splice(bi, 1);
			for (const t of terms) if (h.text.includes(t.value)) covered.add(t.value);
			best.push({ h });
		}
		best.sort((a, b) => a.h.line - b.h.line);
		for (const { h } of best) {
			const entry = `${path}:${h.line}: ${h.text.trim().slice(0, 140)}`;
			if (used + entry.length + 1 > options.maxChars) return lines.length > 1 ? lines.join("\n") : undefined;
			lines.push(entry);
			used += entry.length + 1;
		}
	}
	return lines.length > 1 ? lines.join("\n") : undefined;
}

/**
 * Language-agnostic prior on where a fix usually lives: implementation files over
 * tests, fixtures, generated code and data/docs. It only reorders; it never drops a file.
 */
export function pathPrior(path: string): number {
	const p = path.toLowerCase();
	const name = p.split("/").pop() ?? p;
	let w = 1;
	if (/(^|\/)(tests?|__tests__|spec|specs|testdata|fixtures?|__fixtures__|mocks?|e2e)(\/|$)/.test(p)) w *= 0.35;
	if (/(^|[._-])(test|tests|spec)[._-]|_test\.|\.test\.|\.spec\.|tests?\.[a-z]+$/.test(name)) w *= 0.35;
	if (/\.gen\.|_gen\.|generated|\.pb\.|\.min\./.test(name)) w *= 0.3;
	if (/\.(json|ya?ml|toml|lock|md|txt|csv|xml|html?|svg)$/.test(name)) w *= 0.4;
	if (/(^|\/)(docs?|examples?|benchmarks?|vendor|third_party)(\/|$)/.test(p)) w *= 0.5;
	return w;
}

const EXCLUDES = ["!.git", "!node_modules", "!target", "!dist", "!build", "!vendor", "!.venv", "!*.lock", "!*.min.*", "!*.map", "!.stratum-ctx"];

/** Run ripgrep in `cwd` for the terms. Returns [] on any failure or timeout (fail open). */
export function searchTerms(cwd: string, terms: Term[], timeoutMs = 3000): Hit[] {
	if (!terms.length) return [];
	const args = ["--no-heading", "--line-number", "--fixed-strings", "--max-count", "20", "--max-columns", "240", "--max-filesize", "1M", "--no-messages"];
	for (const g of EXCLUDES) args.push("-g", g);
	for (const t of terms) args.push("-e", t.value);
	args.push(".");
	try {
		const r = spawnSync("rg", args, { cwd, encoding: "utf8", timeout: timeoutMs, maxBuffer: 8 * 1024 * 1024 });
		if (r.error || typeof r.stdout !== "string") return [];
		return parseRg(r.stdout).slice(0, 4000);
	} catch {
		return [];
	}
}

export function buildBriefing(cwd: string, task: string, options: BriefingOptions = DEFAULT_BRIEFING): string | undefined {
	const terms = briefingTerms(task);
	return renderBriefing(searchTerms(cwd, terms), terms, options);
}
