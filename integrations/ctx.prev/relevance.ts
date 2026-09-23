// Language-agnostic relevance terms. Identifiers are extracted lexically,
// never parsed, so this works for any programming language or log format.

export interface Term {
	value: string;
	weight: number;
}

const STOP = new Set([
	"the", "and", "for", "with", "that", "this", "these", "those", "from", "into", "when", "then", "than",
	"should", "would", "could", "must", "does", "doesn", "have", "has", "not", "but", "are", "was", "were",
	"will", "can", "all", "any", "each", "only", "also", "some", "such", "what", "which", "where", "while",
	"file", "files", "code", "line", "lines", "test", "tests", "error", "errors", "value", "values",
	"return", "returns", "function", "method", "class", "fix", "bug", "issue", "expected", "actual",
	"instead", "make", "sure", "use", "used", "using", "get", "set", "new", "old", "true", "false", "null",
]);

/**
 * Extract weighted terms from free text (task description, assistant intent,
 * tool arguments). Quoted strings and code-like identifiers weigh more than prose.
 */
export function extractTerms(text: string, limit = 60): Term[] {
	const weights = new Map<string, number>();
	const bump = (value: string, weight: number) => {
		const key = value.trim();
		if (key.length < 3 || key.length > 120) return;
		if (STOP.has(key.toLowerCase())) return;
		weights.set(key, Math.max(weights.get(key) ?? 0, weight));
	};
	for (const m of text.matchAll(/[`'"]([^`'"\n]{3,100})[`'"]/g)) bump(m[1], 10);
	for (const m of text.matchAll(/[A-Za-z_$][\w$]*(?:(?:\.|::|->)[A-Za-z_$][\w$]*)+/g)) {
		bump(m[0], 8); // qualified names: a.b, a::b, a->b
		for (const part of m[0].split(/\.|::|->/)) bump(part, 5);
	}
	for (const m of text.matchAll(/\b[A-Za-z_$][\w$]{2,}\b/g)) {
		const word = m[0];
		const codeLike = /[a-z][A-Z]|_|\$|^[A-Z][a-z]+[A-Z]|^[A-Z0-9_]{4,}$/.test(word);
		bump(word, codeLike ? 6 : 1);
	}
	for (const m of text.matchAll(/[\w./-]+\.[A-Za-z0-9]{1,6}\b/g)) bump(m[0], 7); // file names
	return [...weights.entries()]
		.map(([value, weight]) => ({ value, weight }))
		.sort((a, b) => b.weight - a.weight || a.value.localeCompare(b.value))
		.slice(0, limit);
}

/** Merge term lists, keeping the maximum weight per term. */
export function mergeTerms(...lists: Term[][]): Term[] {
	const merged = new Map<string, number>();
	for (const list of lists) for (const t of list) merged.set(t.value, Math.max(merged.get(t.value) ?? 0, t.weight));
	return [...merged.entries()].map(([value, weight]) => ({ value, weight })).sort((a, b) => b.weight - a.weight);
}

/**
 * Score each line by weighted term hits with an IDF-like damping, so that
 * terms appearing on many lines contribute less. O(lines × terms).
 */
export function scoreLines(lines: string[], terms: Term[]): Float64Array {
	const scores = new Float64Array(lines.length);
	if (!terms.length) return scores;
	const lowered = lines.map(l => l.toLowerCase());
	for (const term of terms) {
		const needle = term.value.toLowerCase();
		let df = 0;
		for (const line of lowered) if (line.includes(needle)) df++;
		if (!df) continue;
		const w = term.weight / Math.sqrt(df);
		for (let i = 0; i < lowered.length; i++) if (lowered[i].includes(needle)) scores[i] += w;
	}
	return scores;
}
