// Requirement hits: when a task starts, point the agent at the written requirements
// (tickets, specs, ADRs, RFCs) that mention the task's own identifiers.
//
// Why: an agent that searches only the source tree can miss the document that specifies the
// expected behaviour. The repo card names the requirement directories once per session; this
// names the individual documents for each task. The motivating case is one issue in one
// repository (DEV): it passed in exactly the runs that read the ticket specifying it.
//
// Local and advisory. It runs a fixed-string ripgrep limited to the requirement directories the
// repo card detected, executes nothing else, and says the hint is unverified. The searches are
// asynchronous and share one time budget, so they never block the host. It fails open: any
// error or timeout gives no hint.

import { existsSync } from "node:fs";
import { basename, join } from "node:path";
import { extractTerms, type Term } from "./relevance";
import { Budget, rg } from "./rg";

export interface SpecDoc {
	path: string;
	/** Matched task terms, most distinctive first. */
	terms: string[];
	/** True when the document's file name carries an id the task names (e.g. V2-045). */
	named: boolean;
	score: number;
}

export interface SpecHitOptions {
	maxDocs: number;
	maxChars: number;
	timeoutMs: number;
}

export const DEFAULT_SPEC_HITS: SpecHitOptions = { maxDocs: 3, maxChars: 600, timeoutMs: 3000 };

/** Identifier- or path-like tokens only: no code fragments with spaces or punctuation. */
const CLEAN_TERM = /^[A-Za-z_$][\w$]*(?:(?:\.|::|\/|-)[A-Za-z_$][\w$]*)*(?:\.[A-Za-z0-9]{1,6})?$/;

// Built-in type and exception names common to many languages: they occur in most documents.
const COMMON_NAMES = new Set([
	"ValueError", "TypeError", "KeyError", "IndexError", "RuntimeError", "AttributeError", "AssertionError",
	"NotImplementedError", "OSError", "IOError", "FileNotFoundError", "PermissionError", "TimeoutError",
	"StopIteration", "ImportError", "ModuleNotFoundError", "LookupError", "ArithmeticError", "ZeroDivisionError",
	"Exception", "BaseException", "RangeError", "ReferenceError", "SyntaxError", "ArgumentException",
	"ArgumentNullException", "InvalidOperationException", "NullReferenceException", "NotSupportedException",
	"IllegalArgumentException", "IllegalStateException", "NullPointerException", "JSONDecodeError",
	"sys.path", "os.path", "os.environ", "self", "this", "None", "null", "undefined", "String", "Object",
]);

/**
 * Is a term distinctive enough to look up in requirement documents? Compound identifiers
 * only: snake_case, qualified or path names, camelCase or PascalCase with two or more words,
 * long CONSTANT names, and file names. Single words, even quoted or in capitals, occur in too
 * many documents to point at one.
 */
export function distinctive(value: string): boolean {
	if (value.length < 5 || !CLEAN_TERM.test(value) || COMMON_NAMES.has(value)) return false;
	if (/^__\w+__$/.test(value)) return false; // dunder names (__init__, __pycache__)
	const compound = /[a-z0-9][A-Z]/.test(value) || /[A-Za-z0-9]_[A-Za-z0-9]/.test(value) || /[./]|::|-/.test(value);
	return compound || /^[A-Z0-9]{12,}$/.test(value); // or a long CONSTANT such as an env var name
}

/**
 * Terms worth looking up in requirement documents: distinctive code-like identifiers from the
 * task text (see `distinctive`). Plain words are left out because prose occurs everywhere.
 */
export function specTerms(task: string, limit = 16): Term[] {
	return extractTerms(task, 120)
		.filter(t => t.weight >= 5 && distinctive(t.value))
		.sort((a, b) => b.weight - a.weight || b.value.length - a.value.length || a.value.localeCompare(b.value))
		.slice(0, limit);
}

// Standards, encodings and model names that look like ticket ids (UTF-8, SHA-256, ISO-8601, ...).
const NOT_TICKETS = new Set(["UTF", "UCS", "SHA", "MD", "ISO", "IEC", "IEEE", "ECMA", "ES", "CVE", "CWE", "GPT", "HTTP", "TLS", "SSL",
	"IPV", "IP", "UUID", "BASE", "X", "H", "AES", "RSA", "ECDSA", "CRC", "PCI", "WCAG", "S", "AVX", "ARM", "C", "U", "RFC3339"]);

/** Ticket-style ids named in the task, e.g. `V2-045`, `ABC-123`, `RFC-7`, `ADR-0012`; not `UTF-8` or `SHA-256`. */
export function taskIds(task: string, limit = 8): string[] {
	const ids = new Set<string>();
	for (const m of task.matchAll(/\b([A-Z][A-Z0-9]{0,9})-(\d{1,6})\b/g)) {
		if (NOT_TICKETS.has(m[1])) continue;
		ids.add(`${m[1]}-${m[2]}`);
		if (ids.size >= limit) break;
	}
	return [...ids];
}

/**
 * Rank requirement documents. `matches` maps a document path to the task terms it contains;
 * `named` lists documents whose file name carries an id from the task; `totalDocs` is the number
 * of files in the requirement directories (for IDF). Pure.
 */
export function rankSpecDocs(
	matches: Map<string, Set<string>>,
	terms: Term[],
	totalDocs: number,
	named: Set<string> = new Set(),
	maxDocs = DEFAULT_SPEC_HITS.maxDocs,
): SpecDoc[] {
	const weight = new Map(terms.map(t => [t.value, t.weight]));
	const df = new Map<string, number>();
	for (const found of matches.values()) for (const t of found) df.set(t, (df.get(t) ?? 0) + 1);
	const n = Math.max(totalDocs, matches.size, 1);
	const idf = (t: string) => Math.log(1 + n / (df.get(t) ?? 1));
	const scored: SpecDoc[] = [];
	for (const path of new Set([...matches.keys(), ...named])) {
		const found = [...(matches.get(path) ?? [])].sort((a, b) => (weight.get(b) ?? 1) * idf(b) - (weight.get(a) ?? 1) * idf(a) || a.localeCompare(b));
		const isNamed = named.has(path);
		// One shared identifier is weak evidence in a document collection; ask for two, unless the
		// task names the document itself.
		if (!isNamed && found.length < 2) continue;
		const score = found.reduce((s, t) => s + (weight.get(t) ?? 1) * idf(t), 0) + (isNamed ? 1000 : 0);
		scored.push({ path, terms: found, named: isNamed, score });
	}
	scored.sort((a, b) => b.score - a.score || a.path.localeCompare(b.path));
	const top = scored.find(d => !d.named)?.score ?? 0;
	// Named documents always qualify; others need evidence comparable to the best one.
	return scored.filter(d => d.named || d.score >= 0.5 * top).slice(0, maxDocs);
}

export function renderSpecHint(docs: SpecDoc[], maxChars = DEFAULT_SPEC_HITS.maxChars): string | undefined {
	if (!docs.length) return undefined;
	const head = "[stratum: requirement docs that mention this task (local text search; unverified): ";
	const tail = " — if one of them specifies this task, read it before editing.]";
	const parts: string[] = [];
	let used = head.length + tail.length;
	for (const d of docs) {
		const shown = d.terms.slice(0, 3).join(", ");
		const more = d.terms.length > 3 ? `, +${d.terms.length - 3}` : "";
		const why = d.named ? (shown ? `named in the task; ${shown}${more}` : "named in the task") : `${shown}${more}`;
		const entry = `${d.path} (${why})`;
		if (used + entry.length + 3 > maxChars) break;
		parts.push(entry);
		used += entry.length + 3;
	}
	return parts.length ? `${head}${parts.join(" · ")}${tail}` : undefined;
}

// --max-count bounds the matching lines per document, so a huge document cannot flood the output.
const RG_BASE = ["--no-messages", "--max-filesize", "1M", "--hidden", "-g", "!.git"];

/** Which task terms each requirement document contains (one fixed-string ripgrep call). */
export async function searchSpecDirs(cwd: string, dirs: string[], terms: Term[], budget = new Budget(DEFAULT_SPEC_HITS.timeoutMs, DEFAULT_SPEC_HITS.timeoutMs)): Promise<Map<string, Set<string>>> {
	const out = new Map<string, Set<string>>();
	if (!dirs.length || !terms.length) return out;
	const args = [...RG_BASE, "--no-heading", "--no-line-number", "--null", "--only-matching", "--fixed-strings", "--max-count", "50"];
	for (const t of terms) args.push("-e", t.value);
	args.push("--", ...dirs);
	const stdout = await rg(args, cwd, budget.next());
	if (stdout === undefined) return out;
	for (const line of stdout.split("\n")) {
		const nul = line.indexOf("\0");
		if (nul <= 0) continue;
		const path = line.slice(0, nul).replace(/^\.\//, "");
		const match = line.slice(nul + 1);
		let set = out.get(path);
		if (!set) out.set(path, (set = new Set()));
		set.add(match);
	}
	// A path containing a newline is split by the line parser; keep only paths that exist.
	for (const path of [...out.keys()]) if (!existsSync(join(cwd, path))) out.delete(path);
	return out;
}

/** Requirement documents whose file name contains one of the ids the task names. */
export async function namedSpecDocs(cwd: string, dirs: string[], ids: string[], budget = new Budget(DEFAULT_SPEC_HITS.timeoutMs, DEFAULT_SPEC_HITS.timeoutMs)): Promise<Set<string>> {
	const out = new Set<string>();
	if (!dirs.length || !ids.length) return out;
	const stdout = await rg([...RG_BASE, "--files", "--", ...dirs], cwd, budget.next());
	if (stdout === undefined) return out;
	// Whole-id match: `v2-045.md` or `v2-045-title.md`, but not `v2-0451.md`.
	const patterns = ids.map(id => new RegExp(`(^|[^a-z0-9])${id.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([^0-9]|$)`));
	for (const raw of stdout.split("\n")) {
		const path = raw.replace(/^\.\//, "");
		if (!path) continue;
		const name = basename(path).toLowerCase();
		if (patterns.some(re => re.test(name)) && existsSync(join(cwd, path))) out.add(path);
	}
	return out;
}

/**
 * Build the hint for one task. `dirs` are workspace-relative requirement directories (from the
 * repo card's detection) and `totalDocs` their file count. Returns undefined when nothing
 * qualifies.
 */
export async function buildSpecHint(cwd: string, task: string, dirs: string[], totalDocs: number, options: SpecHitOptions = DEFAULT_SPEC_HITS): Promise<string | undefined> {
	if (!dirs.length) return undefined;
	const terms = specTerms(task);
	const ids = taskIds(task);
	if (!terms.length && !ids.length) return undefined;
	// Both searches share one budget: at most `timeoutMs` for the whole hint.
	const budget = new Budget(options.timeoutMs, options.timeoutMs);
	const matches = await searchSpecDirs(cwd, dirs, terms, budget);
	const named = await namedSpecDocs(cwd, dirs, ids, budget);
	return renderSpecHint(rankSpecDocs(matches, terms, totalDocs, named, options.maxDocs), options.maxChars);
}
