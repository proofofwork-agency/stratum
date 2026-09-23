import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";

// Experimental provider-context transform. The stored session remains intact;
// only stale source-search results in the outgoing request are shortened.
const ELIDABLE = new Set(["read", "grep", "glob"]);
function positiveSetting(name: string, fallback: number): number {
  const raw = process.env[name];
  if (!raw || !/^[1-9]\d*$/.test(raw)) return fallback;
  const value = Number(raw);
  return Number.isSafeInteger(value) && value <= 128 ? value : fallback;
}
const KEEP_RECENT = positiveSetting("STRATUM_ELIDE_KEEP", 16);
const CHECKPOINT = positiveSetting("STRATUM_ELIDE_CHECKPOINT", 16);
const MIN_LENGTH = 512;

export default function (pi: ExtensionAPI) {
  pi.on("context", event => {
    const sourceResults: number[] = [];
    for (let i = 0; i < event.messages.length; i++) {
      const message = event.messages[i];
      if (message.role === "toolResult" && !message.isError && ELIDABLE.has(message.toolName)) {
        sourceResults.push(i);
      }
    }
    const eligible = sourceResults.length - KEEP_RECENT;
    const cutoff = Math.floor(eligible / CHECKPOINT) * CHECKPOINT;
    if (cutoff <= 0) return;
    const old = new Set(sourceResults.slice(0, cutoff));
    let changed = false;
    const messages = event.messages.map((message, i) => {
      if (!old.has(i) || message.role !== "toolResult") return message;
      let removed = 0;
      const content = message.content.map(block => {
        if (block.type !== "text" || block.text.length < MIN_LENGTH) return block;
        removed += block.text.length;
        return { ...block, text: `[Stratum: ${message.toolName} result omitted from this model request (${block.text.length} characters). The complete result remains in the session transcript. Read the source again if needed.]` };
      });
      if (!removed) return message;
      changed = true;
      return { ...message, content };
    });
    return changed ? { messages } : undefined;
  });
}
