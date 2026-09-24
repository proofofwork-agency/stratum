import { describe, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { moduleStem, nameTokens, sharedDirs, testHint } from "../test-hints";

function tree(files: Record<string, string>): string {
	const dir = mkdtempSync(join(tmpdir(), "stratum-th-"));
	for (const [rel, body] of Object.entries(files)) {
		mkdirSync(join(dir, rel, ".."), { recursive: true });
		writeFileSync(join(dir, rel), body);
	}
	return dir;
}

describe("test hints (language-agnostic)", () => {
	test("module stems skip generic names", async () => {
		expect(moduleStem("src/runtime/event-decoder.ts")).toBe("event-decoder");
		expect(moduleStem("pkg/index.ts")).toBeUndefined();
		expect(moduleStem("crate/src/lib.rs")).toBeUndefined();
		expect(moduleStem("app/frames.rs")).toBe("frames");
	});

	test("finds referencing tests across languages, name matches first, excludes non-tests", async () => {
		const dir = tree({
			"src/frames.rs": "pub fn pong() {}",
			"tests/serde_roundtrip.rs": "use crate::frames;",
			"tests/frames_test.rs": "mod frames;",
			"src/other.rs": "use frames;",
			"pkg/request.go": "package pkg",
			"pkg/request_test.go": "// request tests",
		});
		const hint = await testHint(dir, ["src/frames.rs"]);
		if (hint === undefined) return; // ripgrep unavailable
		expect(hint).toContain("tests/frames_test.rs");
		expect(hint).toContain("tests/serde_roundtrip.rs");
		expect(hint).not.toContain("src/other.rs");
		expect(await testHint(dir, ["pkg/request.go"])).toContain("pkg/request_test.go");
	});

	test("a nearby unrelated test never outranks a referencing one; same-dir tests are only a fallback", async () => {
		const dir = tree({
			"src/ui/button.ts": "export const button = 1;",
			"src/ui/other.test.ts": "// unrelated",
			"test/button.test.ts": "import { button } from '../src/ui/button';",
			"test/panel.spec.ts": "import { button } from '../src/ui/button';",
			"pkg/calc.go": "package pkg",
			"pkg/misc_test.go": "package pkg",
		});
		const hint = await testHint(dir, ["src/ui/button.ts"]);
		if (hint === undefined) return; // ripgrep unavailable
		expect(hint).toContain("test/button.test.ts, test/panel.spec.ts");
		expect(hint).not.toContain("src/ui/other.test.ts");
		// No test names or mentions `calc`: fall back to tests in the same directory.
		expect(await testHint(dir, ["pkg/calc.go"])).toContain("pkg/misc_test.go");
	});

	test("multi-package repo: own-package tests first; other packages only if they reference the package", async () => {
		const files: Record<string, string> = {
			"Cargo.toml": "[workspace]",
			"crates/proto/Cargo.toml": "[package]",
			"crates/proto/src/frames.rs": "pub fn f() {}",
			"crates/proto/tests/frames_roundtrip.rs": "use proto::frames;",
			"crates/pager/Cargo.toml": "[package]",
			"crates/pager/tests/ghost_frames.rs": "// paints frames",
			"crates/hub/Cargo.toml": "[package]",
			"crates/hub/tests/remote.rs": "use proto::frames;",
		};
		const dir = tree(files);
		const hint = await testHint(dir, ["crates/proto/src/frames.rs"]);
		if (hint === undefined) return; // ripgrep unavailable
		expect(hint).toContain("package crates/proto (Cargo.toml)");
		expect(hint).toContain("crates/proto/tests/frames_roundtrip.rs");
		expect(hint).not.toContain("ghost_frames");
		expect(hint).not.toContain("crates/hub/tests/remote.rs");
		// Without an own-package test, only consumers that name the package qualify.
		delete files["crates/proto/tests/frames_roundtrip.rs"];
		const dir2 = tree(files);
		const hint2 = (await testHint(dir2, ["crates/proto/src/frames.rs"])) ?? "";
		expect(hint2).toContain("crates/hub/tests/remote.rs");
		expect(hint2).not.toContain("ghost_frames");
	});

	test("mirror layouts: qualified mentions and shared directory names order the tests", async () => {
		const dir = tree({
			"pyproject.toml": "[project]",
			"src/app/state/incremental.py": "def f(): pass",
			"tests/unit/test_metrics.py": "# incremental metrics",
			"tests/unit/state/test_graph.py": "# incremental graph",
			"tests/unit/state/test_sig.py": "from app.state.incremental import f",
		});
		const hint = await testHint(dir, ["src/app/state/incremental.py"]);
		if (hint === undefined) return; // ripgrep unavailable
		expect(hint).toContain("tests/unit/state/test_sig.py, tests/unit/state/test_graph.py, tests/unit/test_metrics.py");
		expect(sharedDirs("src/app/state/a.py", "tests/unit/state/t.py")).toBe(1);
	});

	test("colocated tests win over same-named tests in other directories", async () => {
		const dir = tree({
			"go.mod": "module x",
			"clients/openrouter/client.go": "package openrouter",
			"clients/openrouter/client_test.go": "package openrouter",
			"clients/ollama/client_test.go": "package ollama",
		});
		const hint = await testHint(dir, ["clients/openrouter/client.go"]);
		if (hint === undefined) return; // ripgrep unavailable
		expect(hint).toContain("clients/openrouter/client_test.go");
		expect(hint).not.toContain("ollama");
	});

	test("a package without tests of its own is not reported", async () => {
		const dir = tree({
			"Game.sln": "",
			"Mods.Common/Mods.Common.csproj": "<Project/>",
			"Mods.Common/Traits/Health.cs": "class Health {}",
			"Game.Test/Game.Test.csproj": "<Project/>",
			"Game.Test/HealthTest.cs": "using Mods.Common; [Test] class HealthTest { Health h; }",
		});
		const hint = await testHint(dir, ["Mods.Common/Traits/Health.cs"]);
		if (hint === undefined) return; // ripgrep unavailable
		expect(hint).not.toContain("package Mods.Common");
		expect(hint).toContain("Game.Test/HealthTest.cs");
	});

	test("separate test projects that mirror the package path qualify", async () => {
		const dir = tree({
			"Game.sln": "",
			"OpenRA.Game/OpenRA.Game.csproj": "<Project/>",
			"OpenRA.Game/FieldLoader.cs": "class FieldLoader {}",
			"OpenRA.Test/OpenRA.Test.csproj": "<Project/>",
			"OpenRA.Test/OpenRA.Game/FieldLoaderTest.cs": "namespace OpenRA.Test { [Test] class FieldLoaderTest {} }",
			"OpenRA.Test/OpenRA.Mods/LoaderTest.cs": "namespace OpenRA.Test { class LoaderTest { FieldLoader f; } }",
		});
		if (spawnSync("rg", ["--version"]).status !== 0) return; // ripgrep unavailable
		const hint = await testHint(dir, ["OpenRA.Game/FieldLoader.cs"]);
		expect(hint).toContain("OpenRA.Test/OpenRA.Game/FieldLoaderTest.cs");
		expect(hint).not.toContain("OpenRA.Mods");
	});

	test("whole-word name matches only", async () => {
		expect(nameTokens("EventDecoderTests.cs")).toEqual(["event", "decoder", "tests", "cs"]);
		expect(nameTokens("catalog_test.py")).toEqual(["catalog", "test", "py"]);
	});

	test("editing a test file itself gives no hint", async () => {
		const dir = tree({ "tests/a_test.py": "x", "src/a.py": "x" });
		expect(await testHint(dir, ["tests/a_test.py"])).toBeUndefined();
	});
});
