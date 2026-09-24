// Asynchronous, bounded ripgrep for the local lookups (test hints, requirement hits, briefing).
//
// OMP runs extension handlers on its own event loop and awaits their promises. A synchronous
// child process would freeze the whole host (TUI, provider streams, in-process subagents) for
// as long as ripgrep runs. This helper never blocks: it spawns ripgrep, enforces a deadline and
// an output cap, and fails open (undefined) on a spawn error, a timeout or an overflow. As
// before, output is used whatever ripgrep's exit status (it exits 2 when some files were
// unreadable but still prints its matches). `--no-config` keeps the user's ripgrep config
// (RIPGREP_CONFIG_PATH) from changing the output format or the files searched.

import { spawn } from "node:child_process";

export const RG_MAX_BYTES = 8 * 1024 * 1024;

export function rg(args: string[], cwd: string, timeoutMs: number, maxBytes = RG_MAX_BYTES): Promise<string | undefined> {
	return new Promise(resolve => {
		if (!(timeoutMs > 0)) {
			resolve(undefined);
			return;
		}
		let out = "";
		let bytes = 0;
		let done = false;
		let child: ReturnType<typeof spawn> | undefined;
		let timer: ReturnType<typeof setTimeout> | undefined;
		const finish = (value: string | undefined) => {
			if (done) return;
			done = true;
			if (timer) clearTimeout(timer);
			try {
				child?.kill("SIGKILL");
			} catch {
				// already gone
			}
			resolve(value);
		};
		try {
			child = spawn("rg", ["--no-config", ...args], { cwd, stdio: ["ignore", "pipe", "ignore"] });
		} catch {
			finish(undefined);
			return;
		}
		timer = setTimeout(() => finish(undefined), timeoutMs);
		child.stdout?.setEncoding("utf8");
		child.stdout?.on("data", (chunk: string) => {
			bytes += Buffer.byteLength(chunk);
			if (bytes > maxBytes) finish(undefined);
			else out += chunk;
		});
		child.on("error", () => finish(undefined));
		child.on("close", () => finish(out));
	});
}

/** A wall-clock budget shared by several ripgrep calls: each call gets at most `perCallMs`. */
export class Budget {
	readonly #deadline: number;
	constructor(totalMs: number, readonly perCallMs: number) {
		this.#deadline = Date.now() + totalMs;
	}
	/** Time left for the next call, capped per call (0 when the budget is spent). */
	next(): number {
		return Math.max(0, Math.min(this.perCallMs, this.#deadline - Date.now()));
	}
}
