// Test hints: after an edit, name the edited file's package and the test files that
// reference the edited module, so the agent can run targeted tests instead of slow full
// suites. The work is local and language-agnostic (package manifests, file names and a
// fixed-string ripgrep over test paths); no test is executed. The hint is appended to
// the new edit result at admission time, which is cache-safe. The ripgrep calls are
// asynchronous and share one wall-clock budget per edit, so a huge repository can delay a hint
// (or lose it) but never freezes the host.

import { readdirSync } from "node:fs";
import { basename, dirname, extname, join } from "node:path";
import { Budget, rg } from "./rg";

/** Per edit: all ripgrep calls together get this much time; a single call at most PER_CALL_MS. */
export const HINT_BUDGET_MS = 2500;
const PER_CALL_MS = 1500;

const TEST_PATH = /(^|\/)(tests?|__tests__|spec|specs|test_?utils?)(\/|$)|(^|[._-])(test|spec)[._-]|_test\.|\.test\.|\.spec\.|Tests?\.[a-z]+$|^test_/i;

/** Module stem used to find referencing tests: `src/a/event-decoder.ts` → `event-decoder`. */
export function moduleStem(path: string): string | undefined {
	const stem = basename(path, extname(path));
	if (!stem || stem.length < 3 || /^(index|mod|main|lib|__init__|init|utils?|types?)$/i.test(stem)) return undefined;
	return stem;
}

async function rgLines(cwd: string, args: string[], budget: Budget): Promise<string[]> {
	const out = await rg(args, cwd, budget.next());
	return out === undefined ? [] : out.split("\n").map(f => f.replace(/^\.\//, "")).filter(Boolean);
}

const EXCLUDE_GLOBS = ["-g", "!node_modules", "-g", "!target", "-g", "!.git", "-g", "!vendor", "-g", "!third_party"];

/** Number of leading path segments shared by two relative paths. */
export function proximity(a: string, b: string): number {
	const x = a.split("/");
	const y = b.split("/");
	let n = 0;
	while (n < x.length - 1 && n < y.length - 1 && x[n] === y[n]) n++;
	return n;
}

// The repo's test-file list, cached briefly per workspace so a burst of edits costs one scan.
const TEST_LIST_TTL_MS = 30_000;
const testListCache = new Map<string, { at: number; files: string[] }>();

async function testFiles(cwd: string, budget: Budget): Promise<string[]> {
	const hit = testListCache.get(cwd);
	if (hit && Date.now() - hit.at < TEST_LIST_TTL_MS) return hit.files;
	const files = (await rgLines(cwd, ["--files", ...EXCLUDE_GLOBS], budget)).filter(f => TEST_PATH.test(f));
	testListCache.set(cwd, { at: Date.now(), files });
	return files;
}

// Package manifests across ecosystems. The nearest one above an edited file marks its package.
const MANIFESTS = new Set(["Cargo.toml", "package.json", "deno.json", "pyproject.toml", "setup.py", "setup.cfg", "go.mod", "pom.xml",
	"build.gradle", "build.gradle.kts", "composer.json", "Gemfile", "mix.exs", "Package.swift", "CMakeLists.txt", "meson.build",
	"BUILD", "BUILD.bazel", "dune-project", "stack.yaml", "pubspec.yaml"]);
const MANIFEST_EXT = /\.(csproj|fsproj|vbproj|cabal|gemspec|nimble|sln)$/;

/** Nearest ancestor directory (workspace-relative; "" is the workspace root) holding a package manifest. */
export function packageRoot(cwd: string, relPath: string): { dir: string; manifest?: string } {
	let dir = dirname(relPath);
	for (let guard = 0; guard < 64; guard++) {
		const rel = dir === "." ? "" : dir;
		let names: string[] = [];
		try {
			names = readdirSync(rel ? join(cwd, rel) : cwd);
		} catch {
			names = [];
		}
		const manifest = names.find(n => MANIFESTS.has(n) || MANIFEST_EXT.test(n));
		if (manifest) return { dir: rel, manifest };
		if (!rel) break;
		dir = dirname(rel);
	}
	return { dir: "" };
}

/** Lower-case word tokens of a file name: `EventDecoderTests.cs` → [event, decoder, tests, cs]. */
export function nameTokens(name: string): string[] {
	return name.replace(/([a-z0-9])([A-Z])/g, "$1 $2").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
}

function containsRun(hay: string[], needle: string[]): boolean {
	if (!needle.length) return false;
	for (let i = 0; i + needle.length <= hay.length; i++) if (needle.every((t, j) => hay[i + j] === t)) return true;
	return false;
}

// Directory names too generic to signal a relationship between a test and a module.
const GENERIC_DIR = /^(src|source|sources|lib|libs|test|tests|spec|specs|__tests__|unit|integration|e2e|pkg|internal|app|main|java|kotlin|scala|core|common|packages|crates|modules)$/i;

/** Specific directory names two paths share anywhere (e.g. `src/x/state/a.py` and `tests/unit/state/t.py` share `state`). */
export function sharedDirs(a: string, b: string): number {
	const names = (p: string) => new Set(dirname(p).split("/").filter(d => d && d !== "." && !GENERIC_DIR.test(d)));
	const x = names(a);
	let n = 0;
	for (const d of names(b)) if (x.has(d)) n++;
	return n;
}

// Inline test markers across languages, for packages whose tests live inside source files.
// (JS/TS tests live in separate test files; markers like `it("` also match `Split("`.)
const INLINE_TEST_MARKERS = ["#[test]", "#[cfg(test)]", "@Test", "[Test]", "[Fact]", "[TestMethod]", "func Test", "def test_", "TEST("];

/** Does a package directory hold tests, as test files or inline test markers? */
async function packageHasTests(cwd: string, dir: string, tests: string[], budget: Budget): Promise<boolean> {
	if (tests.some(f => f.startsWith(`${dir}/`))) return true;
	return (await rgLines(cwd, ["-l", "--fixed-strings", "--no-messages", "--max-count", "1", "--max-filesize", "1M", ...EXCLUDE_GLOBS,
		...INLINE_TEST_MARKERS.flatMap(m => ["-e", m]), dir], budget)).length > 0;
}

export interface TestHintResult {
	pkg?: { dir: string; manifest: string };
	tests: string[];
}

/**
 * Rank candidate test files for an edited file, evidence first: a test named after the
 * module (whole-word match), then one that mentions the module qualified by its parent
 * directory (`state.incremental`, `session-drivers/event-decoder`, `proto::frames`), then one
 * that mentions the bare stem. Shared directory names and path proximity only order tests
 * within a tier. Scope, narrowest first:
 *   1. colocated tests (same directory) when one of them references the module;
 *   2. in a multi-package repo, referencing tests inside the edited file's own package;
 *      in a single-package repo, referencing tests anywhere;
 *   3. referencing tests in other packages that name this package (its consumers) or mirror
 *      its directory name in their path (separate test projects, common in C# and Java);
 *   4. any test in the same directory.
 * The package is reported only when it holds tests of its own.
 */
export async function findReferencingTests(cwd: string, editedPath: string, limit = 5,
	budget = new Budget(HINT_BUDGET_MS, PER_CALL_MS)): Promise<TestHintResult> {
	const pkgRoot = packageRoot(cwd, editedPath);
	const allTests = await testFiles(cwd, budget);
	const pkg = pkgRoot.dir && pkgRoot.manifest && await packageHasTests(cwd, pkgRoot.dir, allTests, budget)
		? { dir: pkgRoot.dir, manifest: pkgRoot.manifest }
		: undefined;
	const inPkg = (f: string) => !pkgRoot.dir || f.startsWith(`${pkgRoot.dir}/`);
	if (!allTests.length) return { pkg, tests: [] };
	const stem = moduleStem(editedPath);
	const grepTests = async (patterns: string[]) => new Set(patterns.length
		? (await rgLines(cwd, ["-l", "--fixed-strings", "--no-messages", "--max-filesize", "1M", ...EXCLUDE_GLOBS, ...patterns.flatMap(x => ["-e", x]), "."], budget)).filter(f => TEST_PATH.test(f))
		: []);
	const mentions = await grepTests(stem ? [stem] : []);
	const parent = basename(dirname(editedPath));
	const qualifiers = stem && parent && parent !== "." ? [`${parent}.${stem}`, `${parent}/${stem}`, `${parent}::${stem}`] : [];
	const qualified = mentions.size ? await grepTests(qualifiers) : new Set<string>();
	const stemTokens = stem ? nameTokens(stem) : [];
	const editedDir = dirname(editedPath);
	const scored = allTests.map(f => {
		const nameHit = containsRun(nameTokens(basename(f)), stemTokens);
		const tier = nameHit ? 3 : qualified.has(f) ? 2 : mentions.has(f) ? 1 : 0;
		return { f, tier, shared: sharedDirs(f, editedPath), prox: proximity(f, editedPath), sameDir: dirname(f) === editedDir, inside: inPkg(f) };
	});
	const rank = (xs: typeof scored) => xs
		.sort((a, b) => b.tier - a.tier || b.shared - a.shared || b.prox - a.prox || a.f.length - b.f.length || a.f.localeCompare(b.f))
		.slice(0, limit)
		.map(x => x.f);
	const colocated = scored.filter(x => x.sameDir);
	if (colocated.some(x => x.tier > 0)) return { pkg, tests: rank(colocated) };
	const inside = scored.filter(x => x.tier > 0 && x.inside);
	if (inside.length) return { pkg, tests: rank(inside) };
	if (pkgRoot.dir) {
		// Outside the package, keep only referencing tests that name the package (its consumers) or
		// mirror it in their path (`OpenRA.Test/OpenRA.Game/FieldLoaderTest.cs` for `OpenRA.Game/...`).
		const name = basename(pkgRoot.dir);
		const users = await grepTests([...new Set([name, name.replace(/-/g, "_")])]);
		const mirrors = (f: string) => dirname(f).split("/").includes(name);
		const outside = scored.filter(x => x.tier > 0 && (users.has(x.f) || mirrors(x.f)));
		if (outside.length) return { pkg, tests: rank(outside) };
	}
	return { pkg, tests: rank(colocated) };
}

/**
 * Build the hint line for edited paths. `unexamined` lists paths the time budget did not reach;
 * they stay eligible for a hint on a later edit.
 */
export async function testHintFor(cwd: string, editedPaths: string[], budgetMs = HINT_BUDGET_MS): Promise<{ hint?: string; unexamined: string[] }> {
	const budget = new Budget(budgetMs, PER_CALL_MS);
	const seen = new Set<string>();
	const found: string[] = [];
	const pkgs: string[] = [];
	const unexamined: string[] = [];
	for (const p of editedPaths) {
		if (TEST_PATH.test(p)) continue; // editing a test itself: no hint needed
		if (seen.has(p)) continue;
		seen.add(p);
		if (found.length >= 5) continue;
		if (budget.next() <= 0) {
			unexamined.push(p);
			continue;
		}
		const r = await findReferencingTests(cwd, p, 5, budget);
		if (r.pkg && !pkgs.includes(`${r.pkg.dir} (${r.pkg.manifest})`)) pkgs.push(`${r.pkg.dir} (${r.pkg.manifest})`);
		for (const t of r.tests) if (!found.includes(t)) found.push(t);
	}
	if (!found.length && !pkgs.length) return { unexamined };
	const parts: string[] = [];
	if (pkgs.length) parts.push(`edited file(s) are in package ${pkgs.slice(0, 3).join(", ")}; scope test runs to it, not the whole repo`);
	if (found.length) parts.push(`likely-relevant test files: ${found.slice(0, 5).join(", ")}`);
	return { hint: `[stratum test hint: ${parts.join("; ")} — targeted tests are much faster than a full suite]`, unexamined };
}

/** The hint line for edited paths, or undefined when nothing relevant is found. */
export async function testHint(cwd: string, editedPaths: string[], budgetMs = HINT_BUDGET_MS): Promise<string | undefined> {
	return (await testHintFor(cwd, editedPaths, budgetMs)).hint;
}
