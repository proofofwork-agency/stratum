import { describe, expect, test } from "bun:test";
import { TailGuard, failureNames, isTestRun, tailGuardMode, tailGuardThreshold } from "../tail-guard";

const FAIL = (name: string) => `FAILED tests/test_x.py::${name} - AssertionError\n1 failed, 9 passed in 0.2s\nCommand exited with code 1`;

const formats: [string, string][] = [
	["FAILED tests/test_api.py::test_code - AssertionError\n1 failed", "tests/test_api.py::test_code"],
	[" FAIL  src/store.test.ts > store > evicts oldest\n Tests: 1 failed", "src/store.test.ts > store > evicts oldest"],
	["● SessionStore › evicts oldest\nTest Suites: 1 failed", "sessionstore › evicts oldest"],
	["not ok 7 - keeps the scrollbar fixed\n# fail 1", "keeps the scrollbar fixed"],
	["test window::tests::clamps ... FAILED\ntest result: FAILED. 1 failed", "window::tests::clamps"],
	["--- FAIL: TestParseEmpty (0.01s)\nFAIL", "testparseempty"],
	["Failed OpenRA.Test.MiniYamlTest.Merge [9 ms]\nFailed! - Failed: 1", "openra.test.miniyamltest.merge"],
];

describe("tail guard", () => {
	test.each(formats)("parses a test failure name", (output, name) => {
		expect(failureNames(output)).toContain(name);
	});
	test("recognizes runners, not unrelated commands", () => {
		for (const command of ["python -m pytest -q", "npx vitest run", "jest", "node --test a.ts", "bun test", "cargo test", "go test ./...", "dotnet test", "npm test", "pnpm run test", "yarn test", "mvn test", "./gradlew test"])
			expect(isTestRun(command)).toBe(true);
		expect(isTestRun("rg test src")).toBe(false);
	});
	test("off by default; configurable K", () => {
		expect(tailGuardThreshold(undefined)).toBeUndefined();
		expect(tailGuardThreshold("off")).toBeUndefined();
		expect(tailGuardThreshold("1")).toBe(3);
		expect(tailGuardThreshold("4")).toBe(4);
		expect(tailGuardMode(undefined)).toBe("hybrid");
		expect(tailGuardMode("streak")).toBe("streak");
		const off = new TailGuard(tailGuardThreshold(undefined));
		for (let i = 0; i < 4; i++) expect(off.observe("pytest", FAIL("x")).note).toBeUndefined();
	});
	test("one note per issue after three unchanged failures", () => {
		const guard = new TailGuard(3, "streak");
		expect(guard.observe("pytest", FAIL("x")).note).toBeUndefined();
		expect(guard.observe("pytest", FAIL("x")).note).toBeUndefined();
		expect(guard.observe("pytest", FAIL("x")).note).toContain("re-read the task statement");
		expect(guard.observe("pytest", FAIL("x")).note).toBeUndefined();
		guard.newIssue();
		for (let i = 0; i < 2; i++) expect(guard.observe("pytest", FAIL("x")).note).toBeUndefined();
		expect(guard.observe("pytest", FAIL("x")).fired).toBe(true);
	});
	test("shrinking failures indicate progress and reset the count", () => {
		const guard = new TailGuard(3, "streak");
		const both = "FAILED tests/a.py::x\nFAILED tests/a.py::y\n2 failed";
		guard.observe("pytest", both);
		guard.observe("pytest", both);
		expect(guard.observe("pytest", FAIL("x")).streak).toBe(1);
		expect(guard.observe("pytest", FAIL("x")).fired).toBe(false);
	});
	test("passing run, non-test command and unrelated failures do not fire", () => {
		const guard = new TailGuard(3, "streak");
		guard.observe("pytest", FAIL("x"));
		expect(guard.observe("rg pytest src", FAIL("x")).testRun).toBe(false);
		expect(guard.observe("pytest", "10 passed in 0.1s\nCommand exited with code 0").failed).toBe(false);
		guard.observe("pytest", FAIL("x"));
		guard.observe("pytest", FAIL("y"));
		expect(guard.observe("pytest", FAIL("x")).fired).toBe(false);
	});
	test("fallback uses kept failure lines for unrecognized test output", () => {
		const guard = new TailGuard(3, "streak");
		const output = "assertion mismatch at foo: expected bar\nCommand exited with code 1";
		expect(guard.observe("bun test", output).names[0]).toMatch(/^failure-/);
		guard.observe("bun test", output);
		expect(guard.observe("bun test", output).fired).toBe(true);
	});
	test("hybrid tracks a named failure through other passing tests", () => {
		const guard = new TailGuard(3);
		guard.observe("pytest tests/a.py", "FAILED tests/a.py::x\n1 failed");
		guard.observe("pytest tests/b.py", "1 passed");
		guard.observe("pytest tests/a.py", "FAILED tests/a.py::x\n1 failed");
		expect(guard.observe("pytest tests/a.py", "FAILED tests/a.py::x\n1 failed").fired).toBe(true);
		expect(guard.observe("pytest tests/a.py", "FAILED tests/a.py::x\n1 failed").fired).toBe(false);
	});
	test("hybrid clears a name only after its file is retested without that failure", () => {
		const guard = new TailGuard(3);
		guard.observe("pytest tests/a.py", "FAILED tests/a.py::x\n1 failed");
		guard.observe("pytest tests/a.py", "1 passed");
		guard.observe("pytest tests/a.py", "FAILED tests/a.py::x\n1 failed");
		expect(guard.observe("pytest tests/a.py", "FAILED tests/a.py::x\n1 failed").fired).toBe(false);
	});
	test("hybrid budget fires on a failed run at turn 40, not on a pass", () => {
		const guard = new TailGuard(3);
		for (let i = 0; i < 39; i++) guard.noteTurn();
		expect(guard.observe("pytest tests/a.py", FAIL("x")).fired).toBe(false);
		guard.noteTurn();
		expect(guard.observe("pytest tests/a.py", "1 passed").fired).toBe(false);
		expect(guard.observe("pytest tests/a.py", FAIL("x")).fired).toBe(true);
		guard.newIssue();
		expect(guard.observe("pytest tests/a.py", FAIL("x")).fired).toBe(false);
	});
});
