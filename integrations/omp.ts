import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";
import { configuration, invoke } from "./bridge.mjs";

export default function (pi: ExtensionAPI) {
  const config = configuration();
  const z = pi.zod;
  pi.registerTool({
    name: "stratum_research", label: "Stratum research",
    description: `Search configured sources (${config.scopes.join(", ")}) locally and return fresh, bounded evidence in one call. Partial retrieval, not exhaustive proof. Budget uses ${config.meter}.`,
    parameters: z.object({ query: z.string(), budget: z.number().int().min(1).max(config.budget).optional() }),
    async execute(_id, params, _update, _ctx, signal) { return invoke("research", params, signal, config); },
  });
  pi.registerTool({
    name: "stratum_expand", label: "Stratum expand",
    description: "Expand a Stratum evidence reference; optional start/end select original line numbers. Rejects changed or deleted evidence.",
    parameters: z.object({ ref: z.string(), start: z.number().int().min(1).optional(), end: z.number().int().min(1).optional(), budget: z.number().int().min(1).max(config.budget).optional() }),
    async execute(_id, params, _update, _ctx, signal) { return invoke("expand", params, signal, config); },
  });
}
