import { Type } from "@earendil-works/pi-ai";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { configuration, invoke } from "./bridge.mjs";

export default function (pi: ExtensionAPI) {
  const config = configuration();
  pi.registerTool({
    name: "stratum_research", label: "Stratum research",
    description: `Search configured sources (${config.scopes.join(", ")}) locally and return fresh, bounded evidence in one call. Partial retrieval, not exhaustive proof. Budget uses ${config.meter}.`,
    parameters: Type.Object({ query: Type.String(), budget: Type.Optional(Type.Integer({ minimum: 1, maximum: config.budget })) }),
    async execute(_id, params, signal) { return invoke("research", params, signal, config); },
  });
  pi.registerTool({
    name: "stratum_expand", label: "Stratum expand",
    description: "Expand a Stratum evidence reference; optional start/end select original line numbers. Rejects changed or deleted evidence.",
    parameters: Type.Object({ ref: Type.String(), start: Type.Optional(Type.Integer({ minimum: 1 })), end: Type.Optional(Type.Integer({ minimum: 1 })), budget: Type.Optional(Type.Integer({ minimum: 1, maximum: config.budget })) }),
    async execute(_id, params, signal) { return invoke("expand", params, signal, config); },
  });
}
