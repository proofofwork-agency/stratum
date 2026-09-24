import { describe, expect, test } from "bun:test";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { buildRepoCard, detectCommands, detectSpecDirs } from "../repo-card";

function tree(files: Record<string, string>): string {
	const dir = mkdtempSync(join(tmpdir(), "stratum-card-"));
	for (const [rel, body] of Object.entries(files)) {
		const p = join(dir, rel);
		mkdirSync(join(p, ".."), { recursive: true });
		writeFileSync(p, body);
	}
	return dir;
}

describe("repo card (language-agnostic manifest detection)", () => {
	test("detects commands across ecosystems without executing anything", () => {
		expect(detectCommands(tree({ "package.json": JSON.stringify({ scripts: { test: "vitest run", lint: "eslint ." } }), "pnpm-lock.yaml": "" }))).toEqual([
			"pnpm run test  (package.json: vitest run)", "pnpm run lint  (package.json: eslint .)",
		]);
		expect(detectCommands(tree({ "pyproject.toml": "[tool.pytest.ini_options]\ntestpaths=['tests']" }))[0]).toStartWith("python3 -m pytest");
		expect(detectCommands(tree({ "Cargo.toml": "[package]" }))[0]).toStartWith("cargo test");
		expect(detectCommands(tree({ "go.mod": "module x" }))[0]).toStartWith("go test ./...");
		expect(detectCommands(tree({ "App.sln": "", "Makefile": "test:\n\tdotnet test\n" }))).toEqual(["dotnet test App.sln", "make test  (Makefile)"]);
	});

	test("card is small, advisory and skips dependency dirs", () => {
		const dir = tree({ "go.mod": "module x", "cmd/main.go": "package main", "node_modules/a/b.js": "x" });
		const card = buildRepoCard(dir)!;
		expect(card.text).toContain("not verified");
		expect(card.text).toContain("cmd/ (1 files)");
		expect(card.text).not.toContain("node_modules");
		expect(card.text.length).toBeLessThan(1400);
	});

	test("names written-requirements dirs (tickets, ADRs) at the top level or under docs/", () => {
		const dir = tree({ "pyproject.toml": "[tool.pytest.ini_options]", "src/a.py": "", "docs/guide.md": "", "docs/tickets/V2-048.md": "spec", "adr/0001.md": "decision" });
		expect(detectSpecDirs(dir)).toEqual(["adr/ (1 files)", "docs/tickets/ (1 files)"]);
		const card = buildRepoCard(dir)!;
		expect(card.text).toContain("written requirements: adr/ (1 files) · docs/tickets/ (1 files)");
		expect(card.text).toContain("include these when searching");
	});

	test("no requirements line without spec-like dirs, and empty ones are skipped", () => {
		const dir = tree({ "go.mod": "module x", "docs/guide.md": "", "cmd/main.go": "" });
		mkdirSync(join(dir, "docs", "tickets"));
		expect(detectSpecDirs(dir)).toEqual([]);
		expect(buildRepoCard(dir)!.text).not.toContain("written requirements");
	});

	test("empty directory gives no card", () => {
		expect(buildRepoCard(mkdtempSync(join(tmpdir(), "stratum-card-empty-")))).toBeUndefined();
	});
});
