import { describe, expect, test } from "bun:test";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { briefingTerms, buildBriefing, parseRg, renderBriefing } from "../briefing";

describe("briefing", () => {
	test("extracts code-like terms, not prose", () => {
		const terms = briefingTerms("The `clampWindow` helper in window.rs returns 11 instead of 10 when MAX_SPAN is reached").map(t => t.value);
		expect(terms).toContain("clampWindow");
		expect(terms).toContain("window.rs");
		expect(terms).toContain("MAX_SPAN");
		expect(terms).not.toContain("instead");
	});

	test("parses ripgrep output with colons in the text", () => {
		expect(parseRg("src/a.rs:12:let x = a::b;\n./b.py:3:x: int = 1")).toEqual([
			{ path: "src/a.rs", line: 12, text: "let x = a::b;" },
			{ path: "b.py", line: 3, text: "x: int = 1" },
		]);
	});

	test("ranks files with rare, co-occurring terms first and respects the budget", () => {
		const terms = [{ value: "clampWindow", weight: 10 }, { value: "MAX_SPAN", weight: 6 }, { value: "config", weight: 1 }];
		const hits = [
			...Array.from({ length: 30 }, (_, i) => ({ path: `noise/f${i}.ts`, line: 1, text: "config value" })),
			{ path: "src/window.ts", line: 40, text: "export function clampWindow(span) {" },
			{ path: "src/window.ts", line: 41, text: "  if (span > MAX_SPAN) return MAX_SPAN + 1;" },
			{ path: "src/other.ts", line: 9, text: "import { clampWindow } from './window';" },
		];
		const out = renderBriefing(hits, terms, { maxFiles: 3, maxLinesPerFile: 3, maxChars: 600 })!;
		const lines = out.split("\n");
		expect(lines[1]).toStartWith("src/window.ts:40:");
		expect(out).toContain("src/window.ts:41:");
		expect(out.length).toBeLessThanOrEqual(600);
	});

	test("works end-to-end with ripgrep on a mixed-language tree (language-agnostic)", async () => {
		const dir = mkdtempSync(join(tmpdir(), "stratum-brief-"));
		mkdirSync(join(dir, "src"));
		mkdirSync(join(dir, "node_modules"));
		writeFileSync(join(dir, "src", "span.go"), "package span\n\nfunc ClampWindow(n int) int {\n\tif n > MaxSpan { return MaxSpan + 1 }\n\treturn n\n}\n");
		writeFileSync(join(dir, "src", "span.cs"), "class Span { int Clamp() => MaxSpan; }\n");
		writeFileSync(join(dir, "node_modules", "junk.js"), "ClampWindow MaxSpan ClampWindow\n");
		const b = await buildBriefing(dir, "ClampWindow returns MaxSpan+1 for large n; expected MaxSpan");
		if (b === undefined) return; // ripgrep unavailable in this environment
		expect(b).toContain("src/span.go:3:");
		expect(b).not.toContain("node_modules");
	});

	test("no terms or no hits means no briefing", () => {
		expect(renderBriefing([], [{ value: "x", weight: 5 }])).toBeUndefined();
		expect(renderBriefing([{ path: "a", line: 1, text: "b" }], [])).toBeUndefined();
	});
});

