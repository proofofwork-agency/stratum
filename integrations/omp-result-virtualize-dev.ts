import { createHash } from "node:crypto";
import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";

// Development prototype. Archives full read results in process memory and
// exposes bounded exact lines on demand. Do not use for persistent sessions.
const MIN_RESULT = 8_000;
const MAX_SELECTED = 5_500;
const MAX_ARCHIVES = 128;
const MAX_ARCHIVE_CHARS = 8_000_000;
const SKIP = new Set(["this", "that", "these", "those", "file", "source", "change", "should", "after", "before", "exactly", "around", "lines", "function"]);

function terms(prompt: string): { value: string; weight: number }[] {
  const marked = [...prompt.matchAll(/[`'\"]([^`'\"\n]{3,100})[`'\"]/g)]
    .map(match => match[1].trim());
  const identifiers = prompt.match(/\b[A-Z][A-Z0-9_]{3,}\b/g) || [];
  const words = (prompt.match(/\b[A-Za-z_$][A-Za-z0-9_$]{3,}\b/g) || [])
    .filter(word => !SKIP.has(word.toLowerCase()));
  const weights = new Map<string, number>();
  for (const word of words) weights.set(word, 1);
  for (const word of identifiers) weights.set(word, 8);
  for (const word of marked) weights.set(word, 12);
  return [...weights].slice(0, 50).map(([value, weight]) => ({ value, weight }));
}

function selected(text: string, objective: string, lineOffset = 0): string | null {
  const lines = text.split("\n");
  const words = terms(objective);
  const frequencies = words.map(({ value }) => lines.reduce((count, line) => count + Number(line.includes(value)), 0));
  const scored: { index: number; score: number }[] = [];
  for (let i = 0; i < lines.length; i++) {
    let score = 0;
    for (let j = 0; j < words.length; j++) {
      if (lines[i].includes(words[j].value)) score += words[j].weight / Math.sqrt(Math.max(1, frequencies[j]));
    }
    if (score) scored.push({ index: i, score });
  }
  const lineHints = [...objective.matchAll(/\b(?:source\s+)?lines?\s+(\d+)\b/gi)]
    .map(match => Number(match[1]) - 1 - lineOffset)
    .filter(index => Number.isSafeInteger(index) && index >= 0 && index < lines.length);
  if (!scored.length && !lineHints.length) return null;
  scored.sort((a, b) => b.score - a.score || a.index - b.index);
  const keep = new Set<number>();
  let budget = MAX_SELECTED - 600;
  const add = (i: number) => {
    if (keep.has(i)) return;
    const cost = lines[i].length + String(i + 1).length + 4;
    if (cost > budget) return;
    keep.add(i);
    budget -= cost;
  };
  for (const index of lineHints) {
    for (let i = Math.max(0, index - 6); i <= Math.min(lines.length - 1, index + 6); i++) add(i);
  }
  for (const hit of scored.slice(0, 8)) {
    for (let i = Math.max(0, hit.index - 5); i <= Math.min(lines.length - 1, hit.index + 9); i++) add(i);
  }
  for (let i = 0; i < Math.min(8, lines.length); i++) add(i);
  let declarations = 0;
  for (let i = 0; i < lines.length && declarations < 12; i++) {
    if (!/^\s*(?:\d+:\s*)?(?:export\s+)?(?:const|let|var|function|class|interface|type|enum|def)\b/.test(lines[i])) continue;
    add(i);
    declarations++;
  }
  let output = "";
  let previous = -2;
  for (const i of [...keep].sort((a, b) => a - b)) {
    const prefix = i > previous + 1 ? "... omitted lines; expand by ref ...\n" : "";
    const next = `${prefix}${i + 1}: ${lines[i]}\n`;
    if (output.length + next.length > MAX_SELECTED) continue;
    output += next;
    previous = i;
  }
  return output.length > 200 ? output : null;
}

export { selected };

export default function (pi: ExtensionAPI) {
  const archives = new Map<string, string>();
  let storedChars = 0;
  let objective = "";
  pi.on("before_agent_start", event => { objective = event.prompt; });
  pi.on("tool_result", event => {
    if (event.toolName !== "read" || event.isError) return;
    let changed = false;
    const content = event.content.map(block => {
      if (block.type !== "text" || block.text.length <= MIN_RESULT) return block;
      const offset = Number(event.input.offset ?? 0);
      const excerpt = selected(block.text, objective, Number.isSafeInteger(offset) && offset >= 0 ? offset : 0);
      if (!excerpt || block.text.length > MAX_ARCHIVE_CHARS) return block;
      const ref = createHash("sha256").update(block.text).digest("hex");
      if (!archives.has(ref)) {
        while (archives.size >= MAX_ARCHIVES || storedChars + block.text.length > MAX_ARCHIVE_CHARS) {
          const oldest = archives.keys().next().value;
          if (!oldest) break;
          storedChars -= archives.get(oldest)!.length;
          archives.delete(oldest);
        }
        archives.set(ref, block.text);
        storedChars += block.text.length;
      }
      changed = true;
      const count = block.text.split("\n").length;
      return { ...block, text: `[Stratum archived read result: ${block.text.length} characters, ${count} result lines, ref ${ref}. Selected exact lines follow. Use stratum_result_expand(ref,start,end) for missing original result lines; edit only after inspecting required context.]\n${excerpt}` };
    });
    return changed ? { content } : undefined;
  });
  pi.registerTool({
    name: "stratum_result_expand", label: "Expand archived read",
    description: "Return an exact numbered range of a read result archived by Stratum. Use the ref from the shortened read response. Each call returns up to 100 result lines and 12 KB.",
    parameters: pi.zod.object({ ref: pi.zod.string().regex(/^[0-9a-f]{64}$/), start: pi.zod.number().int().min(1), end: pi.zod.number().int().min(1) }),
    async execute(_id, params) {
      const source = archives.get(params.ref);
      if (!source) return { content: [{ type: "text", text: "Archive ref unavailable; read the source again." }] };
      const lines = source.split("\n");
      if (params.end < params.start || params.end - params.start >= 100 || params.start > lines.length) {
        return { content: [{ type: "text", text: `Request 1-100 lines within 1-${lines.length}.` }] };
      }
      const end = Math.min(params.end, lines.length);
      const exact = lines.slice(params.start - 1, end).map((line, i) => `${params.start + i}: ${line}`).join("\n");
      if (exact.length > 12_000) return { content: [{ type: "text", text: "Result exceeds 12 KB; request fewer lines." }] };
      return { content: [{ type: "text", text: `${params.ref} result lines ${params.start}-${end} of ${lines.length}\n${exact}` }] };
    },
  });
}
