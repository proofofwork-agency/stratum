import { describe, expect, test } from "bun:test";
import { slimPayload, slimSystemPrompt, slimToolDescription, unavailableSchemes } from "../slim";

const ctx = { tools: new Set(["read", "write", "edit", "bash", "grep", "glob"]), noSkills: true };

describe("slim (conservative prefix pruning)", () => {
	test("read: drops non-source input modes, keeps selector and hashline contracts verbatim", () => {
		const desc = [
			"Read files, directories.",
			"## Selectors — append `:<sel>` to `path` (e.g. `src/foo.ts:50-200`)",
			"- `:50-200` — inclusive | `:-60` — last 60 lines",
			"- SQLite (`.sqlite`, `.db`): tables",
			"- Archives (`.zip` family): members",
			"- URLs → reader-mode clean text",
			"- `ssh://host/<path>` reads remote file",
			"- Internal URIs — all schemes take selectors. `artifact://<id>` recovers spilled output; page with `:N-M`.",
			"Summary footer names elided ranges? Re-issue ONLY those ranges. NEVER guess `..`/`…` content.",
		].join("\n");
		const r = slimToolDescription("read", desc, ctx);
		expect(r.text).toContain("`:50-200` — inclusive");
		expect(r.text).toContain("artifact://<id>");
		expect(r.text).toContain("NEVER guess");
		expect(r.text).not.toContain("SQLite");
		expect(r.text).not.toContain("Archives");
		expect(r.text).not.toContain("ssh://");
		expect(r.removed).toBe(4);
	});

	test("grep/glob: drop references to the absent task/scout tool and empty wrappers", () => {
		const g = slimToolDescription("grep", "<critical>\n- MUST use instead of shell `grep`/`rg`.\n\n- Open-ended multi-round search MUST use Task + scout, not chained calls.\n</critical>", ctx);
		expect(g.text).toContain("MUST use instead of shell");
		expect(g.text).not.toContain("Task + scout");
		const gl = slimToolDescription("glob", "Globs.\n<avoid>\n\nOpen-ended multi-round discovery → Task + scout.\n</avoid>\n<output>x</output>", ctx);
		expect(gl.text).not.toContain("<avoid>");
		expect(gl.text).toContain("<output>x</output>");
	});

	test("keeps task/scout text when a task tool exists", () => {
		const withTask = { tools: new Set([...ctx.tools, "task"]), noSkills: true };
		expect(slimToolDescription("grep", "- Open-ended search MUST use Task + scout.", withTask).text).toContain("Task + scout");
	});

	test("system prompt: removes unavailable internal URL schemes but keeps artifact:// and rules", () => {
		const sys = ["# Internal URLs\nMost FS/bash tools auto-resolve these to FS paths.\n- `skill://<name>`: instructions\n- `rule://<name>`: details\n- `agent://<id>`: output\n- `artifact://<id>`: content\n- `mcp://<uri>`: MCP resource\n# 5. Verify\n- NEVER yield non-trivial work without deliverable proof."];
		const r = slimSystemPrompt(sys, ctx);
		expect(r.parts[0]).toContain("artifact://<id>");
		expect(r.parts[0]).toContain("rule://<name>");
		expect(r.parts[0]).toContain("NEVER yield non-trivial work");
		expect(r.parts[0]).not.toContain("skill://");
		expect(r.parts[0]).not.toContain("agent://");
		expect(r.parts[0]).not.toContain("mcp://");
	});

	test("payload: rewrites only descriptions (OpenAI and Anthropic shapes), never parameters; deterministic", () => {
		const params = { type: "object", properties: { path: { type: "string" } } };
		const payload = {
			model: "m",
			tools: [
				{ type: "function", function: { name: "read", description: "Read.\n- SQLite (`.db`): tables", parameters: params } },
				{ name: "grep", description: "Search.\n- Open-ended multi-round search MUST use Task + scout.", input_schema: params },
			],
		};
		const a = slimPayload(payload, ctx)!;
		const b = slimPayload(payload, ctx)!;
		expect(JSON.stringify(a.payload)).toBe(JSON.stringify(b.payload));
		const tools = (a.payload as any).tools;
		expect(tools[0].function.parameters).toBe(params);
		expect(tools[0].function.description).toBe("Read.");
		expect(tools[1].input_schema).toBe(params);
		expect(tools[1].description).toBe("Search.");
		expect(slimPayload({ tools: [{ type: "function", function: { name: "read", description: "Read." } }] }, ctx)).toBeUndefined();
	});
});

test("schemes whose tools are present are kept", () => {
	const plain = unavailableSchemes({ tools: new Set(["read", "write", "edit", "bash", "grep", "glob"]), noSkills: true });
	expect(plain).toEqual(["agent://", "history://", "local://", "mcp://", "issue://", "pr://", "omp://", "memory://", "skill://"]);
	const rich = unavailableSchemes({ tools: new Set(["read", "task", "mcp__linear__search", "memory_recall", "github_issue"]), noSkills: false });
	expect(rich).toEqual(["omp://"]);
});
