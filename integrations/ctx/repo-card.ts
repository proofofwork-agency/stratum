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
	const text = parts.join("\n");
	return { commands, layout, text: text.length > 1400 ? `${text.slice(0, 1397)}...` : text };
}
