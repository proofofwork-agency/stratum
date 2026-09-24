import { describe, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { buildSpecHint, distinctive, rankSpecDocs, renderSpecHint, specTerms, taskIds } from "../spec-hits";

const hasRg = spawnSync("rg", ["--version"]).status === 0;

describe("terms", () => {
	test("only compound identifiers count as distinctive", () => {
		for (const t of ["append_custody_report", "ProductionDispatchAssessment", "PRODUCTION_EVIDENCE_MISSING",
			"PYTHONDONTWRITEBYTECODE", "sealed-full-battery", "universe.tests", "_load_fixture_helper"]) expect(distinctive(t)).toBe(true);
		for (const t of ["family", "ABORTED", "INSTRUMENT", "ValueError", "RuntimeError", "__pycache__", "sys.path", "a_b"]) expect(distinctive(t)).toBe(false);
	});

	test("specTerms drops prose and code fragments", () => {
		const terms = specTerms("Expected: `assess_production_dispatch()` reports `(\"ROLE_B_CUSTODY_HANDOFF_REQUIRED\",)` for every family.").map(t => t.value);
		expect(terms).toContain("assess_production_dispatch");
		expect(terms).toContain("ROLE_B_CUSTODY_HANDOFF_REQUIRED");
		expect(terms).not.toContain("family");
		expect(terms.every(t => !t.includes(" "))).toBe(true);
	});

	test("taskIds finds ticket-style ids, not standards or encodings", () => {
		expect(taskIds("Ticket V2-045 section 3 declares it; see also ABC-12 and RFC-7.")).toEqual(["V2-045", "ABC-12", "RFC-7"]);
		expect(taskIds("no ids here, only v2-045 in lower case")).toEqual([]);
		expect(taskIds("Decode UTF-8, hash with SHA-256, dates in ISO-8601, fix CVE-2024-1234, compare with GPT-4.")).toEqual([]);
	});
});

describe("ranking", () => {
	const terms = [{ value: "foo_bar", weight: 6 }, { value: "BazQux", weight: 6 }, { value: "NEW_CODE_X", weight: 6 }];

	test("a document needs two shared identifiers unless the task names it", () => {
		const matches = new Map([
			["docs/tickets/T-1.md", new Set(["foo_bar", "BazQux"])],
			["docs/tickets/T-2.md", new Set(["foo_bar"])],
		]);
		expect(rankSpecDocs(matches, terms, 10).map(d => d.path)).toEqual(["docs/tickets/T-1.md"]);
		const named = rankSpecDocs(matches, terms, 10, new Set(["docs/tickets/T-2.md"]));
		expect(named.map(d => d.path)).toEqual(["docs/tickets/T-2.md", "docs/tickets/T-1.md"]);
		expect(named[0].named).toBe(true);
	});

	test("rare identifiers weigh more than common ones", () => {
		const matches = new Map([
			["a.md", new Set(["foo_bar", "BazQux"])],
			["b.md", new Set(["foo_bar", "NEW_CODE_X"])],
			["c.md", new Set(["foo_bar", "BazQux"])],
		]);
		expect(rankSpecDocs(matches, terms, 50)[0].path).toBe("b.md");
	});

	test("weak documents far below the best one are left out", () => {
		const many = [...terms, { value: "alpha_one", weight: 6 }, { value: "beta_two", weight: 6 }, { value: "gamma_three", weight: 6 }];
		const matches = new Map([
			["best.md", new Set(["foo_bar", "BazQux", "NEW_CODE_X", "alpha_one", "beta_two", "gamma_three"])],
			["weak.md", new Set(["foo_bar", "BazQux"])],
		]);
		expect(rankSpecDocs(matches, many, 20).map(d => d.path)).toEqual(["best.md"]);
	});

	test("the rendered hint is bounded and names at most three terms per document", () => {
		const docs = [{ path: "docs/tickets/T-1.md", terms: ["a_1", "b_2", "c_3", "d_4"], named: false, score: 3 }];
		const hint = renderSpecHint(docs)!;
		expect(hint).toContain("docs/tickets/T-1.md (a_1, b_2, c_3, +1)");
		expect(hint.length).toBeLessThanOrEqual(600);
		expect(renderSpecHint([])).toBeUndefined();
		const long = Array.from({ length: 3 }, (_, i) => ({ path: `docs/${"x".repeat(250)}-${i}.md`, terms: ["a_1"], named: false, score: 1 }));
		expect(renderSpecHint(long)!.length).toBeLessThanOrEqual(600);
	});
});

describe.skipIf(!hasRg)("end to end with ripgrep", () => {
	test("names the ticket that specifies the task and ignores source files and weak matches", async () => {
		const root = mkdtempSync(join(tmpdir(), "stratum-spec-"));
		try {
			mkdirSync(join(root, "docs", "tickets"), { recursive: true });
			mkdirSync(join(root, "src"), { recursive: true });
			writeFileSync(join(root, "docs", "tickets", "T-1.md"), "Add NEW_CODE_X to foo_bar when BazQux is empty.\n");
			writeFileSync(join(root, "docs", "tickets", "T-2.md"), "foo_bar was introduced here.\n");
			writeFileSync(join(root, "docs", "tickets", "T-3.md"), "Unrelated.\n");
			writeFileSync(join(root, "src", "a.py"), "def foo_bar():\n    return BazQux\n");
			const hint = (await buildSpecHint(root, "`foo_bar` must return `NEW_CODE_X` when `BazQux` is empty.", ["docs/tickets"], 3))!;
			expect(hint).toContain("docs/tickets/T-1.md");
			expect(hint).not.toContain("T-2.md");
			expect(hint).not.toContain("src/a.py");
			const named = (await buildSpecHint(root, "Implement T-3 exactly as written.", ["docs/tickets"], 3))!;
			expect(named).toContain("docs/tickets/T-3.md (named in the task)");
			expect(await buildSpecHint(root, "Tidy up the README wording.", ["docs/tickets"], 3)).toBeUndefined();
			expect(await buildSpecHint(root, "`foo_bar` again", [], 0)).toBeUndefined();
		} finally {
			rmSync(root, { recursive: true, force: true });
		}
	});

	test("a path with a newline in its name never yields a truncated document name", async () => {
		const root = mkdtempSync(join(tmpdir(), "stratum-spec-nl-"));
		try {
			mkdirSync(join(root, "docs", "tickets"), { recursive: true });
			writeFileSync(join(root, "docs", "tickets", "odd\nname.md"), "foo_bar and BazQux\n");
			const hint = await buildSpecHint(root, "`foo_bar` must handle `BazQux`.", ["docs/tickets"], 1);
			expect(hint ?? "").not.toContain("name.md (");
		} finally {
			rmSync(root, { recursive: true, force: true });
		}
	});

	test("the user's ripgrep config cannot change the results", async () => {
		const root = mkdtempSync(join(tmpdir(), "stratum-spec-rc-"));
		const prior = process.env.RIPGREP_CONFIG_PATH;
		try {
			mkdirSync(join(root, "docs", "tickets"), { recursive: true });
			writeFileSync(join(root, "docs", "tickets", "T-9.md"), "foo_bar twice: foo_bar\n");
			writeFileSync(join(root, "rgrc"), "--column\n--glob=!*.md\n");
			process.env.RIPGREP_CONFIG_PATH = join(root, "rgrc");
			expect(await buildSpecHint(root, "`foo_bar` and `BazQux`", ["docs/tickets"], 1)).toBeUndefined();
			expect(await buildSpecHint(root, "Implement T-9.", ["docs/tickets"], 1)).toContain("docs/tickets/T-9.md (named in the task)");
		} finally {
			if (prior === undefined) delete process.env.RIPGREP_CONFIG_PATH;
			else process.env.RIPGREP_CONFIG_PATH = prior;
			rmSync(root, { recursive: true, force: true });
		}
	});

	test("a missing directory or a failing search gives no hint and does not throw", async () => {
		expect(await buildSpecHint("/nonexistent-stratum-root", "`foo_bar` and `BazQux`", ["docs/tickets"], 3)).toBeUndefined();
	});
});
