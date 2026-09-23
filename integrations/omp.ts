import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { configuration, invoke } from "./bridge.mjs";

export default function (pi: ExtensionAPI) {
  const config = configuration();
  const z = pi.zod;
  pi.registerTool({
    name: "stratum_research", label: "Stratum research",
    description: `Search configured sources (${config.scopes.join(", ")}) locally and return fresh, bounded evidence in one call. Partial retrieval, not exhaustive proof. Budget uses ${config.meter}.`,
    parameters: z.object({ query: z.string(), budget: z.number().int().min(1).max(config.budget).optional() }),
    async execute(_id, params, signal, _update, _ctx) { return invoke("research", params, signal, config); },
  });
  pi.registerTool({
    name: "stratum_expand", label: "Stratum expand",
    description: "Read more of one evidence chunk. Optional start/end are original line numbers and must stay within that evidence item's lines range; search again for neighboring lines. Rejects changed or deleted evidence.",
    parameters: z.object({ ref: z.string(), start: z.number().int().min(1).optional(), end: z.number().int().min(1).optional(), budget: z.number().int().min(1).max(config.budget).optional() }),
    async execute(_id, params, signal, _update, _ctx) { return invoke("expand", params, signal, config); },
  });
  pi.registerTool({
    name: "stratum_locate", label: "Stratum locate",
    description: `When scope and source file path are known, find an exact literal in that fresh indexed file and return bounded numbered lines in one call. Scope must be one of: ${config.scopes.join(", ")}. The path is relative to that scope root. Use research for unknown files or concepts.`,
    parameters: z.object({ scope: z.enum(config.scopes as [string, ...string[]]), path: z.string(), literal: z.string(), budget: z.number().int().min(1).max(config.budget).optional() }),
    async execute(_id, params, signal, _update, _ctx) { return invoke("locate", params, signal, config); },
  });
}
