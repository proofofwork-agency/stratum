// Durable, content-addressed archive for evicted or projected context.
// Every stub Stratum puts in the prompt points here, so recovery is exact:
// the model reads `<path>:a-b` with the host's native read tool.
// No new tool schema is needed, and nothing is lost on process restart.

import { createHash } from "node:crypto";
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

export interface ArchiveEntry {
	ref: string; // sha256 of the stored text
	path: string; // absolute path of the stored text
	lines: number;
	chars: number;
}

export class Archive {
	readonly dir: string;
	#failed = false;

	constructor(dir: string) {
		this.dir = dir;
	}

	/** Store text idempotently. Returns undefined on any I/O failure (callers must fail open). */
	put(text: string, meta: Record<string, unknown> = {}): ArchiveEntry | undefined {
		if (this.#failed) return undefined;
		try {
			const ref = createHash("sha256").update(text).digest("hex");
			const shard = join(this.dir, ref.slice(0, 2));
			const path = join(shard, `${ref}.txt`);
			if (!existsSync(path)) {
				mkdirSync(shard, { recursive: true });
				writeFileSync(path, text, { encoding: "utf8", flag: "wx" });
				appendFileSync(join(this.dir, "index.jsonl"), `${JSON.stringify({ ref, chars: text.length, ...meta })}\n`);
			}
			const lines = text.length === 0 ? 0 : text.split("\n").length;
			return { ref, path, lines, chars: text.length };
		} catch (error) {
			if ((error as NodeJS.ErrnoException)?.code === "EEXIST") {
				const ref = createHash("sha256").update(text).digest("hex");
				return { ref, path: join(this.dir, ref.slice(0, 2), `${ref}.txt`), lines: text.split("\n").length, chars: text.length };
			}
			this.#failed = true; // disk full, permissions, etc. Stop trying, never throw into the host.
			return undefined;
		}
	}

	get(ref: string): string | undefined {
		try {
			return readFileSync(join(this.dir, ref.slice(0, 2), `${ref}.txt`), "utf8");
		} catch {
			return undefined;
		}
	}
}
