// Reconstruct P2 decision kinds from a saved transcript without touching the
// run directory. Same call-by-call fixed-trace approximation as p2replay.ts.
// Usage: bun evals/replay/decision_replay.ts RUN_DIR
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { applyWorkingSet, DEFAULT_CONFIG, newState } from "../../integrations/ctx-next/working-set";

const runDir = process.argv[2];
if (!runDir) throw new Error("RUN_DIR required");
const runConfig = JSON.parse(readFileSync(join(runDir, "run-config.json"), "utf8"));
const overrides = JSON.parse(runConfig.ctx_env?.STRATUM_CTX_CONFIG ?? "{}");
const config = { ...DEFAULT_CONFIG, ...overrides };
const messages = readFileSync(join(runDir, "transcript.jsonl"), "utf8")
	.split("\n").filter(Boolean).flatMap(line => {
		try { const message = JSON.parse(line).message; return message ? [message] : []; }
		catch { return []; } // active writer may leave a partial final line
	});
const state = newState();
let nextPath = 0;
const archiver = { put: (content: string) => ({ path: `/replay-archive/${nextPath++}.txt`, lines: content.split("\n").length }) };
let calls = 0, checkpoints = 0;
for (let i = 0; i < messages.length; i++) {
	if (messages[i].role !== "assistant") continue;
	const result = applyWorkingSet(structuredClone(messages.slice(0, i)), state, config, archiver);
	calls++;
	if (result.checkpointCommitted) checkpoints++;
}
const kinds = { "earlier-task": 0, "aged-result": 0, "written-view": 0, "old-args": 0 };
for (const decision of Object.values(state.decisions)) {
	if (decision.kind in kinds) kinds[decision.kind as keyof typeof kinds]++;
}
console.log(JSON.stringify({ source: "reconstructed by replay", calls, checkpoints, kinds,
	decisions: Object.keys(state.decisions).length, config: overrides }));
