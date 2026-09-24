import { describe, expect, test } from "bun:test";
import { appendOnlyModel, archiveReadback, newCheckpointDecisions } from "../index";

describe("appendOnlyModel", () => {
	test("Anthropic/Claude models are append-only; GLM and others are not", () => {
		expect(appendOnlyModel({ provider: "anthropic", id: "claude-opus-5-5" })).toBe(true);
		expect(appendOnlyModel({ provider: "anthropic", id: "claude-fable-5-1" })).toBe(true);
		expect(appendOnlyModel({ provider: "zai", id: "glm-5.3-flash" })).toBe(false);
		expect(appendOnlyModel({ provider: "openai", id: "gpt-6-sol" })).toBe(false);
		expect(appendOnlyModel(undefined)).toBe(false);
	});
});

test("checkpoint telemetry contains only newly committed ids, kinds and original chars", () => {
	const rows = newCheckpointDecisions({ "r:old": true }, {
		"r:old": { kind: "aged-result", chars: 500 },
		"r:new": { kind: "earlier-task", chars: 8000 },
		"a:new": { kind: "old-args", chars: 1200 },
	});
	expect(rows).toEqual([{ id: "r:new", kind: "earlier-task", chars: 8000 }, { id: "a:new", kind: "old-args", chars: 1200 }]);
});

test("archive read-back telemetry matches read and bash access only", () => {
	const dir = "/tmp/session/ctx-archive";
	expect(archiveReadback("read", { path: `${dir}/ab/file.txt:1-20` }, dir)).toContain("file.txt");
	expect(archiveReadback("bash", { command: `cat ${dir}/ab/file.txt` }, dir)).toContain("cat ");
	expect(archiveReadback("read", { path: "/tmp/other/file.txt" }, dir)).toBeUndefined();
	expect(archiveReadback("bash", { command: `echo ${dir}/ab/file.txt` }, dir)).toBeUndefined();
});
