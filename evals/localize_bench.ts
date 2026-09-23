// Offline localization benchmark for the Stratum briefing (no model calls).
//
// Pseudo-tasks come from a repository's history. The query is a fix commit's
// subject+body; the target is the set of non-test source files the commit changed.
// We search the repository at HEAD (a proxy: paths must still exist), and report
// file-level Acc@1/3/5 of the briefing ranking plus search latency.
//
// Leakage guard: NEVER run this on repositories that sealed (held-out) gate tasks
// were mined from. For Gate v1 those are pi, llm and OpenRA (and forks of them).
//
// Usage: bun evals/localize_bench.ts <repo> [maxCommits=200]
// Output: aggregate JSON only.

import { spawnSync } from "node:child_process";
import { briefingTerms, pathPrior, parseRg, renderBriefing, searchTerms } from "../integrations/ctx/briefing";

const repo = process.argv[2];
const maxCommits = Number(process.argv[3] ?? 200);
if (!repo) throw new Error("usage: localize_bench.ts <repo> [maxCommits]");
const FORBIDDEN = [/(^|\/)(ds_)?pi@/, /(^|\/)llm@/, /openra/i];
if (FORBIDDEN.some(re => re.test(repo))) throw new Error(`Refusing held-out source repo: ${repo}`);

function git(args: string[]): string {
	const r = spawnSync("git", args, { cwd: repo, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
	return r.stdout ?? "";
}

const TEST_RE = /(^|\/)(tests?|__tests__|spec|specs|testdata|fixtures?)(\/|$)|(^|[._-])(test|spec)[._-]|_test\.|\.test\.|\.spec\.|Tests?\.[a-z]+$/i;
const SRC_RE = /\.(ts|tsx|js|mjs|cjs|py|rs|go|cs|java|kt|rb|php|c|cc|cpp|h|hpp|swift|scala|lua|dart|zig)$/;

const log = git(["log", "--no-merges", "--format=%H%x1f%s%x1f%b%x1e", "-n", String(maxCommits * 4)]);
const samples: { sha: string; query: string; targets: string[] }[] = [];
for (const rec of log.split("\x1e")) {
	const [sha, subject, body] = rec.trim().split("\x1f");
	if (!sha || !subject) continue;
	const query = `${subject}\n${(body ?? "").split(/\n(?:Co-Authored-By|Signed-off-by|Change-Id):/i)[0]}`.trim();
	if (query.length < 25) continue;
	const files = git(["show", "--name-only", "--format=", sha]).split("\n").filter(Boolean);
	const targets = files.filter(f => SRC_RE.test(f) && !TEST_RE.test(f));
	if (!targets.length || files.length > 8) continue;
	const existing = targets.filter(f => git(["cat-file", "-e", `HEAD:${f}`]) !== undefined && spawnSync("git", ["cat-file", "-e", `HEAD:${f}`], { cwd: repo }).status === 0);
	if (!existing.length) continue;
	samples.push({ sha, query, targets: existing });
	if (samples.length >= maxCommits) break;
}

let hit1 = 0, hit3 = 0, hit5 = 0, withBriefing = 0, ms = 0;
for (const s of samples) {
	const terms = briefingTerms(s.query);
	const t0 = performance.now();
	const hits = searchTerms(repo, terms);
	ms += performance.now() - t0;
	const text = renderBriefing(hits, terms, { maxFiles: 5, maxLinesPerFile: 1, maxChars: 100000 });
	if (!text) continue;
	withBriefing++;
	const files = [...new Set(text.split("\n").slice(1).map(l => l.split(":")[0]))];
	const rank = files.findIndex(f => s.targets.includes(f));
	if (rank === 0) hit1++;
	if (rank >= 0 && rank < 3) hit3++;
	if (rank >= 0 && rank < 5) hit5++;
}
const n = samples.length;
console.log(JSON.stringify({
	repo, samples: n, with_briefing: withBriefing,
	acc_at_1: n ? +(hit1 / n).toFixed(3) : null,
	acc_at_3: n ? +(hit3 / n).toFixed(3) : null,
	acc_at_5: n ? +(hit5 / n).toFixed(3) : null,
	mean_search_ms: n ? +(ms / n).toFixed(1) : null,
	label: "offline proxy (commit message as query, HEAD tree); not evidence of agent speedup",
}));
