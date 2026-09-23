// P4: conservative prefix slimming.
//
// The fixed prefix (system prompt + tool schemas) is re-sent on every provider
// call; on short tasks it is most of all processed tokens. This module removes
// ONLY text about capabilities that do not exist in the current session: disabled
// skills, absent tools such as task/scout, MCP, GitHub caches, memory, subagent
// URIs, and read modes irrelevant to source code (SQLite, archives, media, web,
// ssh). Contracts, rules, safety and behavioural guidance stay verbatim.
//
// It is deterministic, so the prefix is byte-identical on every call and prompt
// caching is unaffected. Every removal is a whole line or a whole section, and
// the result is auditable with a plain diff.

export interface SlimContext {
	/** Tool names actually available to the model this session. */
	tools: Set<string>;
	/** Skills disabled (e.g. `--no-skills`). */
	noSkills: boolean;
}

export interface SlimReport {
	before: number;
	after: number;
	removedLines: number;
}

/** Internal URI schemes that need capabilities absent from a plain coding session. */
function unavailableSchemes(ctx: SlimContext): string[] {
	const schemes = ["agent://", "history://", "local://", "mcp://", "issue://", "pr://", "omp://", "memory://"];
	if (ctx.noSkills) schemes.push("skill://");
	return schemes;
}

function mentionsAbsentTask(line: string, ctx: SlimContext): boolean {
	return !ctx.tools.has("task") && /\bTask \+ scout\b|\bTask\/scout\b|→ Task\b/.test(line);
}

/** Drop whole lines that only describe unavailable capabilities. */
function pruneLines(text: string, ctx: SlimContext, extra: RegExp[] = []): { text: string; removed: number } {
	const schemes = unavailableSchemes(ctx);
	let removed = 0;
	const out: string[] = [];
	for (const line of text.split("\n")) {
		const t = line.trim();
		const isBullet = /^[-*]\s|^`/.test(t);
		const absentScheme = isBullet && schemes.some(s => t.includes(s)) && !t.includes("artifact://");
		if (absentScheme || mentionsAbsentTask(t, ctx) || extra.some(re => re.test(t))) {
			removed++;
			continue;
		}
		out.push(line);
	}
	// Collapse empty wrapper blocks such as "<avoid>\n\n</avoid>" left behind by pruning.
	let result = out.join("\n").replace(/<(\w[\w-]*)>\s*<\/\1>\n?/g, "");
	result = result.replace(/\n{3,}/g, "\n\n");
	return { text: result, removed };
}

// Read-tool lines about non-source inputs (irrelevant in a code workspace; the
// behaviour stays available, only its documentation is pruned).
const READ_EXTRA: RegExp[] = [
	/^- SQLite\b/,
	/^- Archives\b/,
	/^- Documents →/,
	/^- URLs →/,
	/^- `ssh:\/\//,
	/^- Videos\b/,
	/^- `\?q=<question>`/,
	/^- `:img`/,
	/^- Bare image path/,
	/^Literal `:`, `\?`, `#` → percent-encode/,
	/^- SHOULD use `read` \(not browser\)/,
];

/** Prune one tool description. Unknown tools are returned unchanged. */
export function slimToolDescription(name: string, description: string, ctx: SlimContext): { text: string; removed: number } {
	if (typeof description !== "string" || !description) return { text: description, removed: 0 };
	switch (name) {
		case "read":
			return pruneLines(description, ctx, READ_EXTRA);
		case "glob":
			return pruneLines(description, ctx, [/`memory:\/\/` glob patterns/]);
		case "bash":
			return pruneLines(description, ctx, ctx.noSkills ? [/^- Skill instructions resolve as `skill:\/\//] : []);
		case "grep":
		case "write":
		case "edit":
			return pruneLines(description, ctx);
		default:
			return { text: description, removed: 0 };
	}
}

/** Remove whole system-prompt sections/lines about unavailable capabilities. */
export function slimSystemPrompt(parts: string[], ctx: SlimContext): { parts: string[]; report: SlimReport } {
	let removedLines = 0;
	const before = parts.reduce((a, p) => a + p.length, 0);
	const out = parts.map(part => {
		if (typeof part !== "string") return part;
		let text = part;
		if (ctx.noSkills) {
			// The skills catalogue block is empty or irrelevant when skills are disabled.
			text = text.replace(/<skills>[\s\S]*?<\/skills>\n?/g, m => {
				removedLines += m.split("\n").length;
				return "";
			});
		}
		// Only the capability-catalogue section is pruned; rules, safety and project
		// instructions elsewhere in the system prompt are never touched.
		text = text.replace(/(^|\n)(# Internal URLs\n[\s\S]*?)(?=\n# |\n<[a-z][\w-]*>|$)/, (_m, lead: string, section: string) => {
			const pruned = pruneLines(section, ctx);
			removedLines += pruned.removed;
			return lead + pruned.text;
		});
		return text;
	});
	const after = out.reduce((a, p) => a + p.length, 0);
	return { parts: out, report: { before, after, removedLines } };
}

type ToolShape = { type?: string; function?: { name?: string; description?: string }; name?: string; description?: string };

/**
 * Rewrite tool descriptions inside a provider payload (OpenAI-compatible
 * `tools[].function` or Anthropic-style `tools[]` with `description`). The
 * parameter schemas are never touched. Returns undefined when nothing changed.
 */
export function slimPayload(payload: unknown, ctx: SlimContext): { payload: unknown; report: SlimReport } | undefined {
	if (!payload || typeof payload !== "object") return undefined;
	const body = payload as { tools?: ToolShape[] };
	if (!Array.isArray(body.tools) || !body.tools.length) return undefined;
	let before = 0;
	let after = 0;
	let removedLines = 0;
	let changed = false;
	const tools = body.tools.map(tool => {
		const fn = tool.function && typeof tool.function === "object" ? tool.function : undefined;
		const name = String(fn?.name ?? tool.name ?? "");
		const desc = fn ? fn.description : tool.description;
		if (typeof desc !== "string") return tool;
		const slim = slimToolDescription(name, desc, ctx);
		before += desc.length;
		after += slim.text.length;
		removedLines += slim.removed;
		if (slim.text === desc) return tool;
		changed = true;
		return fn ? { ...tool, function: { ...fn, description: slim.text } } : { ...tool, description: slim.text };
	});
	if (!changed) return undefined;
	return { payload: { ...(payload as object), tools }, report: { before, after, removedLines } };
}
