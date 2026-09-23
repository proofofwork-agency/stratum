import { describe, expect, test } from "bun:test";
import { projectLog } from "../project-log";
import { extractTerms } from "../relevance";
import { normalizeOutput } from "../text";

/** Rebuild the normalized text from a projection plus its recoverable ranges. Proves losslessness. */
function reconstruct(text: string, normalized: string): string {
	const src = normalized.split("\n");
	const out: string[] = [];
	for (const line of text.split("\n")) {
		const m = /^… \[(\d+) lines omitted: lines (\d+)-(\d+)\]$/.exec(line);
		if (m) out.push(...src.slice(Number(m[2]) - 1, Number(m[3])));
		else out.push(line);
	}
	return out.join("\n");
}

function pytestOutput(): string {
	const lines = ["============================= test session starts ==============================",
		"platform darwin -- Python 3.12.4, pytest-8.3.2, pluggy-1.5.0", "rootdir: /work/repo", "collected 412 items", ""];
	for (let f = 0; f < 30; f++) lines.push(`tests/unit/test_mod${f}.py ${".".repeat(12)}                                   [ ${String(f * 3).padStart(2)}%]`);
	lines.push("tests/unit/test_parser.py ....F...                                          [ 98%]", "",
		"=================================== FAILURES ===================================",
		"_________________________ test_parse_empty_header ______________________________", "",
		"    def test_parse_empty_header():",
		">       assert parse_header(\"\") == Header(fields=[])",
		"E       AssertionError: assert Header(fields=None) == Header(fields=[])",
		"E         Differing attributes: ['fields']", "",
		"tests/unit/test_parser.py:88: AssertionError",
		"=========================== short test summary info ============================",
		"FAILED tests/unit/test_parser.py::test_parse_empty_header - AssertionError: assert Header(fields=None) == Header(fields=[])",
		"========================= 1 failed, 411 passed in 3.21s =========================");
	return lines.join("\n");
}

function cargoOutput(): string {
	const lines: string[] = [];
	for (let i = 0; i < 80; i++) lines.push(`   Compiling crate-${i} v0.${i}.3`);
	lines.push("    Finished `test` profile [unoptimized + debuginfo] target(s) in 41.20s",
		"     Running unittests src/lib.rs (target/debug/deps/engine-0f3c2a)", "", "running 57 tests");
	for (let i = 0; i < 56; i++) lines.push(`test engine::tests::case_${i} ... ok`);
	lines.push("test engine::window::tests::clamps_upper_bound ... FAILED", "", "failures:", "",
		"---- engine::window::tests::clamps_upper_bound stdout ----",
		"thread 'engine::window::tests::clamps_upper_bound' panicked at src/window.rs:212:9:",
		"assertion `left == right` failed", "  left: 11", " right: 10",
		"note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace", "", "failures:",
		"    engine::window::tests::clamps_upper_bound", "",
		"test result: FAILED. 56 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.02s", "",
		"error: test failed, to rerun pass `--lib`");
	return lines.join("\n");
}

function jestOutput(): string {
	const lines = [" PASS  src/util/format.test.ts", " PASS  src/util/clock.test.ts"];
	for (let i = 0; i < 60; i++) lines.push(`    ✓ formats case ${i} (${i % 7} ms)`);
	lines.push(" FAIL  src/session/store.test.ts", "  ● SessionStore › evicts the oldest entry when full", "",
		"    expect(received).toEqual(expected) // deep equality", "",
		"    Expected: [\"b\", \"c\"]", "    Received: [\"a\", \"b\", \"c\"]", "",
		"      41 |     store.put(\"c\", 3);", "    > 42 |     expect(store.keys()).toEqual([\"b\", \"c\"]);", "",
		"      at Object.<anonymous> (src/session/store.test.ts:42:26)", "",
		"Test Suites: 1 failed, 2 passed, 3 total", "Tests:       1 failed, 61 passed, 62 total", "Time:        2.114 s");
	return lines.join("\n");
}

describe("projectLog", () => {
	test("returns small outputs unchanged except for normalization", () => {
		const raw = "\x1b[32mok\x1b[0m  pkg/a  0.01s\r\nPASS\n\n";
		const p = projectLog(raw, { budget: 4000 });
		expect(p.elided).toBe(false);
		expect(p.text).toBe("ok  pkg/a  0.01s\nPASS");
	});

	test("collapses carriage-return progress bars", () => {
		expect(normalizeOutput("Downloading 10%\rDownloading 55%\rDownloading 100%\ndone")).toBe("Downloading 100%\ndone");
	});

	test("pytest: keeps the failure, assertion diff, location and summary; drops dot lines", () => {
		const raw = pytestOutput();
		const p = projectLog(raw, { budget: 1400, exitCode: 1 });
		expect(p.elided).toBe(true);
		expect(p.text).toContain("E       AssertionError: assert Header(fields=None) == Header(fields=[])");
		expect(p.text).toContain("tests/unit/test_parser.py:88: AssertionError");
		expect(p.text).toContain("1 failed, 411 passed");
		expect(p.text).not.toContain("tests/unit/test_mod17.py");
		expect(p.text.length).toBeLessThan(raw.length * 0.6);
		expect(reconstruct(p.text, p.normalized)).toBe(p.normalized);
	});

	test("cargo: keeps the panic, the left/right values and the result; drops compile noise", () => {
		const raw = cargoOutput();
		const p = projectLog(raw, { budget: 1500, exitCode: 101 });
		expect(p.text).toContain("panicked at src/window.rs:212:9");
		expect(p.text).toContain("  left: 11");
		expect(p.text).toContain(" right: 10");
		expect(p.text).toContain("test result: FAILED. 56 passed; 1 failed");
		expect(p.text).not.toContain("Compiling crate-40");
		expect(p.text).not.toContain("case_30 ... ok");
		expect(reconstruct(p.text, p.normalized)).toBe(p.normalized);
	});

	test("jest: keeps expected/received and the source location; drops passing checks", () => {
		const raw = jestOutput();
		const p = projectLog(raw, { budget: 1200, exitCode: 1 });
		expect(p.text).toContain("● SessionStore › evicts the oldest entry when full");
		expect(p.text).toContain("Expected: [\"b\", \"c\"]");
		expect(p.text).toContain("Received: [\"a\", \"b\", \"c\"]");
		expect(p.text).toContain("src/session/store.test.ts:42:26");
		expect(p.text).toContain("Tests:       1 failed, 61 passed, 62 total");
		expect(p.text).not.toContain("formats case 33");
		expect(reconstruct(p.text, p.normalized)).toBe(p.normalized);
	});

	test("relevance terms pull in matching lines of an otherwise uniform log", () => {
		const lines = Array.from({ length: 400 }, (_, i) => `event ${i}: handled request id=${1000 + i}`);
		lines[250] = "event 250: handled request id=1250 via fallbackResolver";
		const p = projectLog(lines.join("\n"), { budget: 900, terms: extractTerms("why does `fallbackResolver` trigger?") });
		expect(p.text).toContain("fallbackResolver");
		expect(reconstruct(p.text, p.normalized)).toBe(p.normalized);
	});

	test("stays near budget and always lossless", () => {
		for (const raw of [pytestOutput(), cargoOutput(), jestOutput()]) {
			for (const budget of [300, 800, 2000]) {
				const p = projectLog(raw, { budget });
				expect(reconstruct(p.text, p.normalized)).toBe(p.normalized);
				const markerChars = p.text.split("\n").filter(l => l.startsWith("… [")).join("\n").length;
				expect(p.text.length - markerChars).toBeLessThanOrEqual(budget + 1);
			}
		}
	});
});
