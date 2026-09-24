// Repo card: a tiny, local, language-agnostic summary of how to build and test the
// workspace, injected once before the first model call. It is detected from manifest
// files only; nothing is executed. It replaces the exploratory calls agents spend
// finding test commands and layout. It is advisory and never a claim that the
// commands pass.

import { existsSync, lstatSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

export interface RepoCard {
	commands: string[];
	layout: string[];
	text: string;
}

const SKIP_DIRS = new Set([".git", "node_modules", "target", "dist", "build", ".venv", "venv", "__pycache__", "bin", "obj", ".stratum-ctx", ".idea", ".vscode", "gocache", "gomodcache", "gopath", "nuget", ".nuget", ".home"]);

function read(path: string, max = 200_000): string | undefined {
	try {
		const st = statSync(path);
		if (!st.isFile() || st.size > max) return undefined;
		return readFileSync(path, "utf8");
	} catch {
		return undefined;
	}
}

function packageRunner(root: string): string {
	if (existsSync(join(root, "bun.lock")) || existsSync(join(root, "bun.lockb"))) return "bun";
	if (existsSync(join(root, "pnpm-lock.yaml"))) return "pnpm";
	if (existsSync(join(root, "yarn.lock"))) return "yarn";
	return "npm";
}

/** Detect build/test/lint commands from manifests in `root` (no execution). */
export function detectCommands(root: string): string[] {
	const out: string[] = [];
	const pkg = read(join(root, "package.json"));
	if (pkg) {
		try {
			const scripts = (JSON.parse(pkg).scripts ?? {}) as Record<string, string>;
			const runner = packageRunner(root);
			for (const name of ["test", "typecheck", "check", "lint", "build"]) {
				if (typeof scripts[name] === "string") {
					const cmd = runner === "npm" ? (name === "test" ? "npm test" : `npm run ${name}`) : `${runner} run ${name}`;
					out.push(`${cmd}  (package.json: ${scripts[name].slice(0, 80)})`);
				}
			}
			if (runner === "bun" && typeof scripts.test !== "string") out.push("bun test  (bun project; narrow with a path filter)");
		} catch {
			// malformed package.json: ignore
		}
	}
	const pyproject = read(join(root, "pyproject.toml"));
	const pytestCfg = pyproject?.includes("[tool.pytest") || existsSync(join(root, "pytest.ini")) || existsSync(join(root, "tox.ini")) || existsSync(join(root, "conftest.py"));
	if (pytestCfg || (pyproject && existsSync(join(root, "tests")))) {
		const py = existsSync(join(root, ".venv", "bin", "python")) ? ".venv/bin/python" : "python3";
		out.push(`${py} -m pytest -q  (narrow with a path or -k)`);
	}
	if (existsSync(join(root, "Cargo.toml"))) out.push("cargo test  (narrow with -p <crate> and a test-name filter)");
	if (existsSync(join(root, "go.mod"))) out.push("go test ./...  (narrow with ./path/to/pkg and -run)");
	try {
		const entries = readdirSync(root);
		const sln = entries.find(e => e.endsWith(".sln"));
		if (sln) out.push(`dotnet test ${sln}`);
		else if (entries.some(e => e.endsWith(".csproj"))) out.push("dotnet test");
	} catch {
		// unreadable root
	}
	const makefile = read(join(root, "Makefile")) ?? read(join(root, "makefile"));
	if (makefile) {
		const targets = [...makefile.matchAll(/^([A-Za-z][\w.-]*)\s*:(?!=)/gm)].map(m => m[1]);
		for (const t of ["test", "tests", "check", "lint", "build"]) if (targets.includes(t)) out.push(`make ${t}  (Makefile)`);
	}
	return [...new Set(out)].slice(0, 8);
}

/** Top-level layout: directories with source-file counts (bounded walk), plus notable files. */
export function detectLayout(root: string, maxEntries = 12): string[] {
	let entries: string[] = [];
	try {
		entries = readdirSync(root).filter(e => !e.startsWith(".") || e === ".github").sort();
	} catch {
		return [];
	}
	const lines: string[] = [];
	const files: string[] = [];
	for (const e of entries) {
		if (SKIP_DIRS.has(e)) continue;
		let st;
		try {
			st = lstatSync(join(root, e)); // never follow symlinks
		} catch {
			continue;
		}
		if (st.isDirectory()) {
			let count = 0;
			let visited = 0; // hard cap on entries examined, independent of file counts
			const stack = [join(root, e)];
			while (stack.length && count < 5000 && visited < 20000) {
				const dir = stack.pop()!;
				let kids: string[] = [];
				try {
					kids = readdirSync(dir);
				} catch {
					continue;
				}
				for (const k of kids) {
					if (++visited >= 20000) break;
					if (SKIP_DIRS.has(k) || k.startsWith(".")) continue;
					const p = join(dir, k);
					try {
						const s2 = lstatSync(p);
						if (s2.isSymbolicLink()) continue;
						if (s2.isDirectory()) stack.push(p);
						else count++;
					} catch {
						// ignore
					}
				}
			}
			lines.push(`${e}/ (${count >= 5000 || visited >= 20000 ? `${count}+` : count} files)`);
		} else if (/^(README|AGENTS|CONTRIBUTING)|\.(sln|toml|json|mod|ya?ml)$|^Makefile$/i.test(e)) {
			files.push(e);
		}
		if (lines.length >= maxEntries) break;
	}
	if (files.length) lines.push(`files: ${files.slice(0, 8).join(", ")}`);
	return lines;
}

const SPEC_NAMES = new Set(["tickets", "ticket", "issues", "specs", "spec", "specifications", "requirements", "adr", "adrs", "decisions", "rfcs", "rfc", "design", "proposals"]);
const DOC_ROOTS = ["docs", "doc", "documentation"];

const DOC_EXT = /\.(md|markdown|mdx|rst|txt|adoc|asciidoc|org|textile|pdf|docx?|html?)$/i;

/** Files under `dir` (bounded walk), and how many of them are written documents. */
function countFiles(dir: string, cap = 2000): { files: number; docs: number } {
	let count = 0;
	let docs = 0;
	let visited = 0;
	const stack = [dir];
	while (stack.length && count < cap && visited < 5000) {
		const d = stack.pop()!;
		let kids: string[] = [];
		try {
			kids = readdirSync(d);
		} catch {
			continue;
		}
		for (const k of kids) {
			if (++visited >= 5000 || k.startsWith(".")) continue;
			try {
				const s = lstatSync(join(d, k));
				if (s.isSymbolicLink()) continue;
				if (s.isDirectory()) stack.push(join(d, k));
				else {
					count++;
					if (DOC_EXT.test(k)) docs++;
				}
			} catch {
				// ignore
			}
		}
	}
	return { files: count, docs };
}

/**
 * Directories that usually hold written requirements (tickets, specs, ADRs, RFCs), at the top
 * level or one level under a docs root. A task's expected behaviour is often specified there
 * rather than in code; an agent that searches only the source tree can miss it. A directory
 * counts only when most of its files are written documents: `spec/` (RSpec, Jasmine) or
 * `issues/` in many code bases hold code, not requirements.
 */
export function findSpecDirs(root: string, max = 4): { dir: string; files: number }[] {
	const out: { dir: string; files: number }[] = [];
	const consider = (rel: string) => {
		try {
			if (!lstatSync(join(root, rel)).isDirectory()) return;
		} catch {
			return;
		}
		const n = countFiles(join(root, rel));
		if (n.files > 0 && n.docs * 2 > n.files) out.push({ dir: rel, files: n.files });
	};
	let top: string[] = [];
	try {
		top = readdirSync(root).sort();
	} catch {
		return [];
	}
	for (const e of top) if (SPEC_NAMES.has(e.toLowerCase())) consider(e);
	for (const d of DOC_ROOTS) {
		if (!top.includes(d)) continue;
		let kids: string[] = [];
		try {
			kids = readdirSync(join(root, d)).sort();
		} catch {
			continue;
		}
		for (const k of kids) if (SPEC_NAMES.has(k.toLowerCase())) consider(`${d}/${k}`);
	}
	return out.slice(0, max);
}

export function detectSpecDirs(root: string, max = 4): string[] {
	return findSpecDirs(root, max).map(s => `${s.dir}/ (${s.files} files)`);
}

export function buildRepoCard(root: string): RepoCard | undefined {
	const commands = detectCommands(root);
	const layout = detectLayout(root);
	if (!commands.length && !layout.length) return undefined;
	const parts = ["[stratum repo card: detected locally from manifests; commands are not verified]"];
	if (commands.length) {
		parts.push(`test/build commands:\n${commands.map(c => `- ${c}`).join("\n")}`);
		parts.push("tip: run only the tests relevant to your change first; full suites can be slow.");
	}
	if (layout.length) parts.push(`layout: ${layout.join(" · ")}`);
	const specs = detectSpecDirs(root);
	if (specs.length) parts.push(`written requirements: ${specs.join(" · ")} — a task's expected behaviour may be specified here; include these when searching for its key terms.`);
	const text = parts.join("\n");
	return { commands, layout, text: text.length > 1400 ? `${text.slice(0, 1397)}...` : text };
}
