import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import registerTools from "./omp.ts";
import { configuration, invoke } from "./bridge.mjs";

// Optional source-root aliases, for example {"oh-my-pi":"omp"}. The index
// remains the access boundary; a prompt cannot name an unconfigured scope.
export default function (pi: ExtensionAPI) {
  registerTools(pi);
  const config = configuration();
  const aliases = JSON.parse(process.env.STRATUM_PREFETCH_PREFIXES || "{}");
  if (process.env.STRATUM_CONTEXT_ELIDE === "1") {
    pi.on("context", event => {
      const positions = event.messages.flatMap((m, i) => m.role === "custom" && m.customType === "stratum-prefetched-evidence" ? [i] : []);
      if (positions.length <= 2) return;
      const protectedPositions = new Set(positions.slice(-2));
      return { messages: event.messages.map((message, i) => {
        if (!positions.includes(i) || protectedPositions.has(i) || message.role !== "custom" || typeof message.content !== "string" || message.content.length < 512) return message;
        const header = message.content.split("\n", 1)[0].slice(0, 240);
        return { ...message, content: `${header}\nOlder source excerpts omitted from this model request; the original remains in the session transcript. Refresh with Stratum tools if needed.` };
      }) };
    });
  }
  pi.on("before_agent_start", async event => {
    const found = [...event.prompt.matchAll(/(?<![\w/.-])([\w.-]+)\/([\w./-]+\.(?:py|ts|tsx|js|jsx|mjs|go|rs|java|md))(?![\w/.-])/g)];
    if (found.length === 1) {
      const prefix = found[0][1];
      const scope = aliases[prefix] || prefix;
      if (!config.scopes.includes(scope)) return;
      const path = found[0][2];
      try {
        const editing = /\b(?:fix|edit|modify|implement|repair|refactor)\b/i.test(event.prompt);
        if (editing && process.env.STRATUM_EDIT_PREFETCH !== "1") return;
        const result = editing
          ? await invoke("bundle", { scope, path, budget: Math.min(config.budget, 3500) }, undefined, config)
          : await invoke("prefetch", { scope, path, query: event.prompt, budget: Math.min(config.budget, 2400) }, undefined, config);
        const value = JSON.parse(result.content[0].text);
        if (!value.evidence?.length) return;
        const content = editing
          ? `Fresh indexed sources for editing ${scope}/${path}. Directory entries: ${(value.neighbors || []).join(", ")}. Entry and direct local imports only; inspect other files when needed.\n${value.evidence.map((e: {path: string, version: string, text: string}) => `${e.path} SHA-256 ${e.version}:\n${e.text}`).join("\n---\n")}`
          : `Fresh source excerpts from ${scope}/${path}, SHA-256 ${value.version}. Partial source data. If asked for an exact literal, copy its spelling and separators exactly. Verify missing details with tools.\n${value.evidence.map((e: {text: string}) => e.text).join("\n---\n")}`;
        const message = {
          customType: "stratum-prefetched-evidence", display: false,
          content,
        };
        if (editing && process.env.STRATUM_EDIT_GUIDANCE === "1") {
          return { message, systemPrompt: [...event.systemPrompt, "For this turn, Stratum has supplied the complete current entry file and direct local imports below. Start with the required edit. Read those files again only after a write or if the supplied excerpt is incomplete."] };
        }
        return { message };
      } catch {
        return;
      }
    }
    if (found.length) return;
    const named = event.prompt.match(/\b(?:in|from) the ([\w-]+)(?: Python)? (?:repository|package)\b/i);
    if (!named) return;
    const prefix = named[1].toLowerCase();
    const scope = aliases[prefix] || prefix;
    if (!config.scopes.includes(scope)) return;
    try {
      const result = await invoke("discover", { scope, query: event.prompt }, undefined, config);
      const value = JSON.parse(result.content[0].text);
      if (!value.evidence?.length) return;
      return { message: {
        customType: "stratum-prefetched-evidence", display: false,
        content: `Fresh indexed declarations for ${value.symbol} in ${scope}. More than one declaration may exist; do not assume uniqueness. Cite the matching path and line.\n${value.evidence.map((e: {path: string, line: number, text: string}) => `${e.path}:${e.line}: ${e.text}`).join("\n")}`,
      } };
    } catch { return; }
  });
}
