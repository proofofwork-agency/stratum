import { describe, expect, test } from "bun:test";
import { appendOnlyModel } from "../index";

describe("appendOnlyModel", () => {
	test("Anthropic/Claude models are append-only; GLM and others are not", () => {
		expect(appendOnlyModel({ provider: "anthropic", id: "claude-opus-5-5" })).toBe(true);
		expect(appendOnlyModel({ provider: "anthropic", id: "claude-fable-5-1" })).toBe(true);
		expect(appendOnlyModel({ provider: "zai", id: "glm-5.3-flash" })).toBe(false);
		expect(appendOnlyModel({ provider: "openai", id: "gpt-6-sol" })).toBe(false);
		expect(appendOnlyModel(undefined)).toBe(false);
	});
});
