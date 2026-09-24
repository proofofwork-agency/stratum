// Replay P2 (working-set.ts) call by call over recorded transcripts. Fixed-trace upper bound:
// it cannot see re-reads the model would make after an eviction. Reports history tokens saved as a
// share of the run's real total tokens (provider usage, incl. cacheRead and the fixed prefix), plus
// the cache economics of each committed checkpoint: after a commit the suffix from the first changed
// message (B tokens, minus the E evicted ones) is re-read uncached once.
//   net ≈ saved − Σ(B − E)·(PRICE_RATIO − 1), in cache-read-token units (PRICE_RATIO = uncached / cached).
import { readFileSync } from "node:fs";
import { join } from "node:path";

const WS = process.env.WS ?? "/Users/danillofelanso/projects/proofofworks/ds/stratum/integrations/ctx-next/working-set.ts";
const { applyWorkingSet, newState, DEFAULT_CONFIG } = await import(WS);
const RUNS = "/Users/danillofelanso/projects/proofofworks/ds/.bench/runs";
const runs = (process.env.RUNS ?? "").split(",").filter(Boolean);
const configs: Record<string, Record<string, unknown>> = JSON.parse(process.env.CONFIGS ?? '{"v2":{}}');
const ratio = Number(process.env.PRICE_RATIO ?? 5);
const json = process.env.JSON === "1";

const chars = (m: any): number => {
	if (typeof m.content === "string") return m.content.length;
	if (!Array.isArray(m.content)) return 0;
	return m.content.reduce((n: number, b: any) => n + (b.text?.length ?? 0) + (b.thinking?.length ?? 0) + (b.arguments ? JSON.stringify(b.arguments).length : 0), 0);
};
let n = 0;
const archiver = { put: (text: string) => ({ path: `/archive/${n++}.txt`, lines: text.split("\n").length }) };

for (const [name, overrides] of Object.entries(configs)) {
	let saved = 0, total = 0, checkpoints = 0, resend = 0, evicted = 0, runsWithCheckpoint = 0;
	for (const run of runs) {
		const msgs = readFileSync(join(RUNS, run, "transcript.jsonl"), "utf8").split("\n").filter(Boolean).map(l => JSON.parse(l).message).filter(Boolean);
		const usage = readFileSync(join(RUNS, run, "events.jsonl"), "utf8").split("\n").filter(l => l.includes('"kind": "provider_response"')).map(l => JSON.parse(l).usage.totalTokens as number);
		total += usage.reduce((a, b) => a + b, 0);
		const state = newState();
		const config = { ...DEFAULT_CONFIG, ...overrides };
		let runCheckpoints = 0;
		for (let i = 0; i < msgs.length; i++) {
			if (msgs[i].role !== "assistant") continue;
			const prefix = msgs.slice(0, i); // history sent on the call that produced assistant message i
			const before = prefix.reduce((s, m) => s + chars(m), 0);
			const r = applyWorkingSet(structuredClone(prefix), state, config, archiver);
			if (r.checkpointCommitted) {
				checkpoints++;
				runCheckpoints++;
				resend += r.stats.affectedSuffixTokens;
				evicted += r.stats.newEvictableChars / 3.6;
			}
			const after = r.messages.reduce((s: number, m: any) => s + chars(m), 0);
			saved += Math.max(0, before - after) / 3.6;
		}
		if (runCheckpoints) runsWithCheckpoint++;
	}
	const uncachedExtra = Math.max(0, resend - evicted);
	const net = saved - uncachedExtra * (ratio - 1);
	const row = {
		config: name, runs: runs.length, total: Math.round(total), saved: Math.round(saved), savedPct: +(100 * saved / total).toFixed(1),
		checkpoints, runsWithCheckpoint, uncachedExtra: Math.round(uncachedExtra), netPct: +(100 * net / total).toFixed(1),
	};
	if (json) console.log(JSON.stringify(row));
	else console.log(`${name.padEnd(28)} history tokens saved ≈ ${row.saved} = ${row.savedPct}% of real total tokens (${runs.length} runs, ${checkpoints} checkpoints in ${runsWithCheckpoint} runs); extra uncached ≈ ${row.uncachedExtra}; net of cache rebuilds ≈ ${row.netPct}% (price ratio ${ratio})`);
}
