// Offline, no-injection sweep of simple tail-guard fire rules on saved transcripts.
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { TailGuard, failureNames, isTestRun } from "../tail-guard";
import { projectLog } from "../project-log";

const ds = resolve(import.meta.dir, "../../../..");
const runsDir = join(ds, ".bench/runs");
const output = join(ds, ".bench/analysis/tail-guard-firepoints.md");
type Event = { turn: number; tokens: number; command: string; output: string; exit?: number };
type Issue = { run: string; arm: string; id: string; sequence: string; solved: boolean; turns: number; tokens: number; events: Event[] };
type Fire = { at: number; tokens: number; names: string[] } | undefined;
type Config = { variant: "V0"|"V1"|"V2"|"V3"|"V4"; k?: number; t?: number; label: string };
const issues: Issue[] = [];
const skipped: string[] = [];
const textOf = (content: unknown) => Array.isArray(content) ? content.map((b: any) => b?.type === "text" ? String(b.text ?? "") : "").join("\n") : "";
const exitOf = (message: any, text: string) => typeof message.details?.exitCode === "number" ? message.details.exitCode : Number(/Command exited with code\s+(\d+)/i.exec(text)?.[1] ?? NaN);
const scope = (command: string) => command.split(/\s+(?:2>&1\s*)?\||\s*;/)[0].trim().replace(/\s+/g, " ");
const pathOf = (name: string) => /^([^\s>]+\.(?:py|ts|tsx|js|jsx|cs))(?:::|\s*>|$)/.exec(name)?.[1];
const covers = (command: string, name: string, oldCommand: string): boolean => {
	const path = pathOf(name);
	if (path && command.includes(path)) return true;
	return scope(command) === scope(oldCommand);
};
const fallback = (output: string) => {
	const lines = projectLog(output, { budget: 3000, exitCode: 1 }).text.split("\n").filter(line =>
		/\b(?:failed|failure|assertion|expected|actual|received|panic|exception|error)\b|^\s*[E×✖●]/i.test(line)
		&& !/\b0\s+(?:failed|failures|errors)\b/i.test(line)
		&& !/^… \[\d+ lines omitted/.test(line)).map(line => line.trim()).slice(0, 16);
	return lines.length ? `failure-${createHash("sha256").update(lines.join("\n")).digest("hex").slice(0, 12)}` : undefined;
};
const fails = (text: string, exit: number | undefined, names: string[]) =>
	/\b[1-9]\d*\s+(?:failed|failures|failing)\b|\btest result:\s*FAILED\b|^\s*Failed!\s+-\s*Failed:\s*[1-9]\d*/im.test(text)
	|| names.length > 0 || (exit !== undefined && Number.isFinite(exit) && exit !== 0 && !/\b0\s+(?:failed|failures)\b/i.test(text));

for (const run of readdirSync(runsDir).sort()) {
	if (!/^(screen1-|screen2-seq-|dev)/.test(run)) continue;
	const path = join(runsDir, run);
	let result: any;
	try { result = JSON.parse(readFileSync(join(path, "result.json"), "utf8")); }
	catch { skipped.push(`${run}: no completed result`); continue; }
	if (!(["vanilla", "stratum-v2"].includes(result.variant))) continue;
	let transcript: any[];
	try { transcript = readFileSync(join(path, "transcript.jsonl"), "utf8").split("\n").filter(Boolean).map(s => JSON.parse(s).message); }
	catch { skipped.push(`${run}: no readable transcript`); continue; }
	const taskIssues: { id: string; solved: boolean }[] = result.grade?.issues?.length
		? result.grade.issues.map((x: any) => ({ id: x.task_id, solved: Boolean(x.final?.passed) }))
		: [{ id: result.task_id, solved: Boolean(result.grade?.passed) }];
	const calls = new Map<string, string>();
	let issueIndex = -1, current: Issue | undefined;
	for (const m of transcript) {
		if (m?.role === "user") {
			issueIndex++;
			if (!taskIssues[issueIndex]) { current = undefined; continue; }
			const x = taskIssues[issueIndex];
			current = { run, arm: result.variant, id: x.id, sequence: result.task_id, solved: x.solved,
				turns: 0, tokens: 0, events: [] };
			issues.push(current);
		} else if (m?.role === "assistant") {
			if (current && m.usage?.totalTokens) { current.turns++; current.tokens += m.usage.totalTokens; }
			for (const block of Array.isArray(m.content) ? m.content : [])
				if (block?.type === "toolCall" && block.name === "bash") calls.set(block.id, String(block.arguments?.command ?? ""));
		} else if (current && m?.role === "toolResult" && m.toolName === "bash") {
			const text = textOf(m.content);
			current.events.push({ turn: current.turns, tokens: current.tokens, command: calls.get(m.toolCallId) ?? "", output: text, exit: exitOf(m, text) });
		}
	}
}
const byId = new Map<string, Issue[]>();
for (const i of issues) byId.set(i.id, [...(byId.get(i.id) ?? []), i]);
const category = (i: Issue) => byId.get(i.id)!.every(x => !x.solved) ? "never-solved" : i.solved ? "solved" : "mixed-failure";
const configs: Config[] = [{ variant: "V0", label: "V0 streak K3", k: 3 }];
for (const k of [3,4,5]) { configs.push({variant:"V1",k,label:`V1 persist K${k}`},{variant:"V2",k,label:`V2 persist+fallback K${k}`}); }
for (const t of [30,40,50]) configs.push({variant:"V3",t,label:`V3 budget T${t}`});
for (const k of [3,4,5]) for (const t of [30,40,50]) configs.push({variant:"V4",k,t,label:`V4 K${k}/T${t}`});

function fire(i: Issue, cfg: Config): Fire {
	const streak = new TailGuard(3, "streak");
	const counts = new Map<string,{count:number,command:string}>();
	for (const e of i.events) {
		if (!isTestRun(e.command)) continue;
		const parsed = failureNames(e.output);
		const bad = fails(e.output, e.exit, parsed);
		if (cfg.variant === "V0") {
			const obs = streak.observe(e.command,e.output,e.exit);
			if (obs.fired) return {at:e.turn,tokens:e.tokens,names:obs.names};
			continue;
		}
		const names = [...parsed];
		if (bad && cfg.variant === "V2" && !names.length) { const f=fallback(e.output); if(f) names.push(f); }
		// A passing run of another file does not clear a tracked name. A run that
		// explicitly covers the same file/command and omits the name does.
		for (const [name,old] of counts)
			if (!names.includes(name) && covers(e.command,name,old.command)) counts.delete(name);
		let persistent = false;
		if (bad) for (const name of names) {
			const old = counts.get(name);
			const count = (old?.count ?? 0)+1;
			counts.set(name,{count,command:e.command});
			if (count >= (cfg.k ?? Infinity)) persistent = true;
		}
		const budget = bad && e.turn >= (cfg.t ?? Infinity);
		if ((cfg.variant === "V1" || cfg.variant === "V2") && persistent || cfg.variant === "V3" && budget || cfg.variant === "V4" && (persistent || budget))
			return { at:e.turn,tokens:e.tokens,names };
	}
	return undefined;
}
const fireMap = new Map<string,Map<Issue,Fire>>();
for (const cfg of configs) fireMap.set(cfg.label,new Map(issues.map(i=>[i,fire(i,cfg)])));
const results = configs.map(cfg=>{
	const fs=fireMap.get(cfg.label)!;
	const inCat=(cat:string)=>issues.filter(i=>category(i)===cat);
	const fCat=(cat:string)=>inCat(cat).filter(i=>fs.get(i)!==undefined);
	const never=fCat("never-solved"), solved=fCat("solved"), mixed=fCat("mixed-failure");
	return {cfg,solved,never,mixed,solvedCount:inCat("solved").length,neverCount:inCat("never-solved").length,mixedCount:inCat("mixed-failure").length,
		turnsAfter:never.reduce((s,i)=>s+i.turns-fs.get(i)!.at,0),tokensAfter:never.reduce((s,i)=>s+i.tokens-fs.get(i)!.tokens,0)};
});
const choose=(excluded?:string)=>{
	const candidates=results.map(r=>{
		const keep=(i:Issue)=>i.sequence!==excluded;
		const solved=issues.filter(i=>category(i)==="solved"&&keep(i));
		const never=issues.filter(i=>category(i)==="never-solved"&&keep(i));
		const f=fireMap.get(r.cfg.label)!;
		const sf=solved.filter(i=>f.get(i));const nf=never.filter(i=>f.get(i));
		return {r,sf,nf,rate:sf.length/Math.max(1,solved.length),pool:nf.reduce((s,i)=>s+i.tokens-f.get(i)!.tokens,0)};
	}).filter(x=>x.rate<=0.05);
	candidates.sort((a,b)=>b.nf.length-a.nf.length || a.sf.length-b.sf.length || b.pool-a.pool || a.r.cfg.label.localeCompare(b.r.cfg.label));
	return candidates[0];
};
const choice=choose();
const sequences=[...new Set(issues.map(i=>i.sequence))].sort();
const loso=sequences.map(s=>({sequence:s,choice:choose(s)?.r.cfg.label??"none"}));
const match=loso.filter(x=>x.choice===choice?.r.cfg.label).length;
const md=[
	"# Tail guard offline fire-point sweep", "",
	"No injection or model calls. Saved transcripts are post-extension and may contain projected outputs; this is an approximation of an admission-time detector. Completed vanilla/stratum-v2 Screen 1, Screen 2 and DEV runs only; the interrupted Screen 2 attempt is excluded.",
	"V0 is the shipped K=3 streak. V1 counts parsed failure names across runs, clearing a name only when a command covering its file/previous command runs without that name. V2 adds hashed project-log failure-line fallbacks. V3 uses a turn budget after a failed test. V4 is V1 OR V3. For solved issue-runs, the turn gap from fire to issue end approximates time before solve.", "",
	`Runs ${new Set(issues.map(i=>i.run)).size}; issue-runs ${issues.length}: ${issues.filter(i=>category(i)==="solved").length} solved, ${issues.filter(i=>category(i)==="never-solved").length} never-solved, ${issues.filter(i=>category(i)==="mixed-failure").length} mixed-failure.`, "",
	"| variant | solved fired | solved turn gap (min/median/max) | never-solved fired | turns after | tokens after (M) | mixed fired |",
	"|---|---:|---:|---:|---:|---:|---:|",
	...results.map(r=>{
		const f=fireMap.get(r.cfg.label)!;const gaps=r.solved.map(i=>i.turns-f.get(i)!.at).sort((a,b)=>a-b);
		return `| ${r.cfg.label} | ${r.solved.length}/${r.solvedCount} | ${gaps.length?`${gaps[0]}/${gaps[Math.floor(gaps.length/2)]}/${gaps.at(-1)}`:"—"} | ${r.never.length}/${r.neverCount} | ${r.turnsAfter} | ${(r.tokensAfter/1e6).toFixed(3)} | ${r.mixed.length}/${r.mixedCount} |`;
	}), "",
	`Selection rule: require solved fire rate ≤5%, then maximize never-solved issue-runs fired; break ties by fewer solved fires and more tokens after fire. Selected: **${choice?.r.cfg.label??"none"}** (${choice?.nf.length??0} never-solved, ${choice?.sf.length??0} solved).`,
	`Leave-one-sequence-out: selected setting remains ${choice?.r.cfg.label??"none"} in ${match}/${sequences.length} omissions.`, "",
	"| omitted sequence | selected setting |", "|---|---|", ...loso.map(x=>`| ${x.sequence} | ${x.choice} |`), "",
	"## Fire points by setting", "", "Each row reports every fired issue-run. The remaining turns/tokens are an upper bound on addressable continuation, not estimated savings.", "",
];
for (const r of results) {
	const fs=fireMap.get(r.cfg.label)!;
	md.push(`### ${r.cfg.label}`, "", "| category | run | issue | fire turn / total | turns to end | tokens to end (M) |", "|---|---|---|---:|---:|---:|");
	for (const i of issues.filter(i=>fs.get(i)).sort((a,b)=>category(a).localeCompare(category(b))||a.id.localeCompare(b.id)||a.run.localeCompare(b.run))) {
		const f=fs.get(i)!;
		md.push(`| ${category(i)} | ${i.run} | ${i.id} | ${f.at}/${i.turns} | ${i.turns-f.at} | ${((i.tokens-f.tokens)/1e6).toFixed(3)} |`);
	}
	md.push("");
}
md.push("## Skipped", "", ...skipped.map(s=>`- ${s}`), "");
writeFileSync(output,md.join("\n"));
console.log(md.slice(0,Math.min(33,md.length)).join("\n"));
