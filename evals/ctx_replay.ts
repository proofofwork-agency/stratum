// Offline replay of the Stratum ctx working-set manager over recorded OMP sessions.
//
// OUTPUT IS AN ESTIMATE, NEVER EVIDENCE. The model's behaviour is held fixed:
// a real run with eviction could take different turns, re-read evicted content,
// or fail. Only live paired runs (evals/gate_v1) support claims.
//
// Per recorded provider call n, the prompt was the system prompt plus messages[0..n).
// We re-apply the policy call by call (state carries over, as in the live
// extension). We then estimate:
//   - prompt tokens:  S + (measured_n − S) × chars(transformed) / chars(original),
//                     where S = the system prompt + schema estimate from call 1
//   - cache:          the longest common prefix, in message units, between consecutive
//                     transformed prompts is treated as cache-read, the rest as uncached input
//   - cost:           priced with the frozen price snapshot (USD per 1M tokens)
// It also verifies cache-stability: outside checkpoint commits, each transformed
// prompt must extend the previous one byte-for-byte.
//
// Usage: bun evals/ctx_replay.ts [--config JSON] [--price input,cacheRead,output] <session.jsonl>...
// Prints aggregate JSON only (no message content).

import { readFileSync } from "node:fs";
import { applyWorkingSet, type Archiver, DEFAULT_CONFIG, type Msg, newState, type WorkingSetConfig } from "../integrations/ctx/working-set";

// In-memory archiver with realistic path lengths, so stub sizes match the live extension.
function memArchiver(): Archiver {
	let n = 0;
	return { put: (t: string) => ({ path: `/Users/x/.omp/agent/sessions/run/artifacts/stratum-ctx/ab/${String(++n).padStart(64, "0")}.txt`, lines: t.split("\n").length }) };
}

interface Usage { input?: number; output?: number; cacheRead?: number; cacheWrite?: number; totalTokens?: number }

const args = process.argv.slice(2);
let config: WorkingSetConfig = { ...DEFAULT_CONFIG };
let price = { input: 0.15, cacheRead: 0.03, output: 0.5 };
const files: string[] = [];
for (let i = 0; i < args.length; i++) {
	if (args[i] === "--config") config = { ...config, ...JSON.parse(args[++i]) };
	else if (args[i] === "--price") {
		const [a, b, c] = args[++i].split(",").map(Number);
		price = { input: a, cacheRead: b, output: c };
	} else files.push(args[i]);
}

function loadMessages(path: string): { messages: Msg[]; compactions: number } {
	const messages: Msg[] = [];
	let compactions = 0;
	for (const line of readFileSync(path, "utf8").split("\n")) {
		if (!line) continue;
		let d: { type?: string; message?: Msg };
		try {
			d = JSON.parse(line);
		} catch {
			continue;
		}
		if (d.type === "compaction" || d.type === "branch_summary") compactions++;
		if (d.type === "message" && d.message && ["user", "assistant", "toolResult"].includes(d.message.role)) messages.push(d.message);
	}
	return { messages, compactions };
}

// Only LLM-visible fields count toward prompt size. Host metadata (usage, details,
// timestamps, provider fields) is never sent to the model, so counting it would bias
// the ratio toward smaller reductions.
const serial = (m: Msg) => {
	const content = typeof m.content === "string"
		? m.content
		: (m.content ?? []).map(b =>
				b.type === "text" ? { t: "text", text: b.text }
				: b.type === "thinking" ? { t: "thinking", thinking: b.thinking }
				: b.type === "toolCall" ? { t: "toolCall", name: b.name, arguments: b.arguments }
				: { t: b.type });
	return JSON.stringify({ role: m.role, content });
};
const tok = (chars: number) => chars / 3.6;

let agg = { sTokens: 0, sessions: 0, skipped: 0, calls: 0, measuredTotal: 0, estTotal: 0, measuredCost: 0, estCost: 0, checkpoints: 0, prefixViolations: 0, reasoningChars: 0, evictedResultChars: 0, evictedArgChars: 0, measuredPeak: 0, estPeak: 0 };
const perSession: { calls: number; measured: number; est: number; checkpoints: number }[] = [];

for (const file of files) {
	const { messages, compactions } = loadMessages(file);
	if (compactions > 0) {
		agg.skipped++;
		continue; // history rewritten by the host; the replay would be wrong
	}
	const assistantIdx = messages.map((m, i) => (m.role === "assistant" ? i : -1)).filter(i => i >= 0);
	if (assistantIdx.length < 3) {
		agg.skipped++;
		continue;
	}
	const state = newState();
	const archiver = memArchiver();
	let S = 0;
	let prev: string[] | undefined;
	let sess = { calls: 0, measured: 0, est: 0, checkpoints: 0 };
	for (let k = 0; k < assistantIdx.length; k++) {
		const a = messages[assistantIdx[k]];
		const u = (a.usage ?? {}) as Usage;
		const measuredPrompt = (u.input ?? 0) + (u.cacheRead ?? 0) + (u.cacheWrite ?? 0);
		if (!measuredPrompt) continue;
		const history = messages.slice(0, assistantIdx[k]);
		const origChars = history.reduce((s, m) => s + serial(m).length, 0);
		if (k === 0) S = Math.max(0, measuredPrompt - tok(origChars));
		const r = applyWorkingSet(history, state, config, archiver);
		const cur = r.messages.map(serial);
		const newChars = cur.reduce((s, x) => s + x.length, 0);
		const estPrompt = S + Math.max(0, measuredPrompt - S) * (origChars ? newChars / origChars : 1);
		// Cache model for the estimate: common prefix with the previous transformed prompt.
		let common = 0;
		if (prev) {
			while (common < prev.length && common < cur.length && prev[common] === cur[common]) common++;
			if (!r.checkpointCommitted && common < prev.length) agg.prefixViolations++;
		}
		const cachedChars = cur.slice(0, common).reduce((s, x) => s + x.length, 0);
		const estCached = Math.min(estPrompt, S + tok(cachedChars) * (origChars ? (measuredPrompt - S) / tok(origChars) : 1));
		const estUncached = Math.max(0, estPrompt - estCached);
		const out = u.output ?? 0;
		agg.calls++;
		agg.sTokens += S;
		sess.calls++;
		agg.measuredTotal += measuredPrompt + out;
		agg.estTotal += estPrompt + out;
		sess.measured += measuredPrompt + out;
		sess.est += estPrompt + out;
		agg.measuredCost += ((u.input ?? 0) * price.input + (u.cacheRead ?? 0) * price.cacheRead + out * price.output) / 1e6;
		agg.estCost += (estUncached * price.input + estCached * price.cacheRead + out * price.output) / 1e6;
		agg.measuredPeak = Math.max(agg.measuredPeak, measuredPrompt);
		agg.estPeak = Math.max(agg.estPeak, estPrompt);
		if (r.checkpointCommitted) {
			agg.checkpoints++;
			sess.checkpoints++;
		}
		agg.reasoningChars += r.stats.reasoningCharsDropped;
		agg.evictedResultChars += r.stats.evictedResultChars;
		agg.evictedArgChars += r.stats.evictedArgChars;
		prev = cur;
	}
	agg.sessions++;
	perSession.push(sess);
}

const pct = (a: number, b: number) => (b ? Number((((a - b) / b) * 100).toFixed(2)) : null);
console.log(
	JSON.stringify(
		{
			label: "ESTIMATE (offline replay; model behaviour held fixed; not evidence)",
			config,
			price,
			sessions: agg.sessions,
			skipped: agg.skipped,
			calls: agg.calls,
			total_tokens_change_pct: pct(agg.estTotal, agg.measuredTotal),
			cost_change_pct: pct(agg.estCost, agg.measuredCost),
			peak_prompt: { measured: Math.round(agg.measuredPeak), estimated: Math.round(agg.estPeak) },
			system_prefix_share_of_measured_pct: Number(((agg.sTokens / agg.measuredTotal) * 100).toFixed(2)),
			system_prefix_share_of_estimated_pct: Number(((agg.sTokens / agg.estTotal) * 100).toFixed(2)),
			checkpoints: agg.checkpoints,
			prefix_violations_outside_checkpoints: agg.prefixViolations,
			dropped_chars: { reasoning: agg.reasoningChars, results: agg.evictedResultChars, args: agg.evictedArgChars },
			per_session_change_pct_quartiles: (() => {
				const v = perSession.filter(s => s.measured > 0).map(s => (s.est - s.measured) / s.measured * 100).sort((a, b) => a - b);
				const q = (p: number) => (v.length ? Number(v[Math.min(v.length - 1, Math.floor(p * v.length))].toFixed(1)) : null);
				return { p25: q(0.25), p50: q(0.5), p75: q(0.75) };
			})(),
		},
		null,
		1,
	),
);
