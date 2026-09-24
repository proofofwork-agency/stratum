import { afterEach, expect, test } from "bun:test";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import stratumContext from "../index";

const prior = { ...process.env };
afterEach(() => {
	for (const key of Object.keys(process.env)) if (!(key in prior)) delete process.env[key];
	for (const [key, value] of Object.entries(prior)) process.env[key] = value;
});

test("committed checkpoint and archive read-back are written to telemetry", () => {
	const root = mkdtempSync(join(tmpdir(), "stratum-s3-telemetry-"));
	try {
		process.env.STRATUM_CTX_MODE = "full";
		process.env.STRATUM_CTX_CONFIG = JSON.stringify({ evictAtUserBoundary: true, boundaryProtectRecent: 0,
			protectRecentAssistant: 1, minResultChars: 10, checkpointMinTokens: 1,
			checkpointMinFraction: 0, horizonFactor: 100 });
		const handlers = new Map<string, ((event: any, ctx: any) => any)[]>();
		stratumContext({ on: (name: string, callback: (event: any, ctx: any) => any) => {
			handlers.set(name, [...(handlers.get(name) ?? []), callback]);
		} } as any);
		const ctx = { cwd: root, model: { provider: "zai", id: "glm-5.3-flash" },
			sessionManager: { getArtifactsDir: () => root, getSessionId: () => "test" } };
		for (const handler of handlers.get("before_agent_start") ?? []) handler({ prompt: "first issue" }, ctx);
		const messages = [
			{ role: "user", content: "first issue" },
			{ role: "assistant", content: [{ type: "toolCall", id: "c1", name: "bash", arguments: { command: "echo first" } }] },
			{ role: "toolResult", toolCallId: "c1", content: [{ type: "text", text: "x".repeat(8000) }] },
			{ role: "assistant", content: [{ type: "text", text: "done" }] },
			{ role: "user", content: "second issue" },
		];
		for (const handler of handlers.get("context") ?? []) handler({ messages }, ctx);
		const dir = join(root, "stratum-ctx");
		for (const handler of handlers.get("tool_result") ?? [])
			handler({ toolName: "read", input: { path: join(dir, "ab", "file.txt:1-2") }, content: [] }, ctx);
		const rows = readFileSync(join(dir, "telemetry.jsonl"), "utf8").trim().split("\n").map(JSON.parse);
		const checkpoint = rows.find(row => row.kind === "context" && row.committed);
		expect(checkpoint?.newDecisions).toEqual([{ id: "r:c1", kind: "earlier-task", chars: 8000 }]);
		expect(rows.some(row => row.kind === "archive_readback" && row.tool === "read")).toBe(true);
	} finally {
		rmSync(root, { recursive: true, force: true });
	}
});
