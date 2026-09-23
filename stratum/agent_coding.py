"""Validate restricted OMP SDK agent events before a candidate is verified."""
from __future__ import annotations

import json

from .core import StratumError


ALLOWED_TOOLS = frozenset({"source_read", "source_search", "source_excerpt", "source_edit", "source_edit_batch", "source_remove_duplicate"})


def parse_agent_events(raw: str, model_id: str) -> dict:
    provider, slash, model = model_id.partition("/")
    if not slash or not provider or not model:
        raise StratumError("Agent model must be provider/model")
    messages = []
    tools = []
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise StratumError("Agent returned malformed JSONL") from exc
        if not isinstance(event, dict):
            raise StratumError("Agent event must be an object")
        if event.get("type") == "tool_execution_start":
            name = event.get("toolName")
            if name not in ALLOWED_TOOLS:
                raise StratumError("Agent invoked a tool outside its restricted surface")
            tools.append(name)
        elif event.get("type") == "message_end":
            message = event.get("message")
            if not isinstance(message, dict):
                raise StratumError("Agent message is malformed")
            if message.get("role") == "assistant":
                if message.get("provider") != provider or message.get("model") != model:
                    raise StratumError("Agent used a different model")
                for block in message.get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "toolCall" and block.get("name") not in ALLOWED_TOOLS:
                        raise StratumError("Agent proposed a tool outside its restricted surface")
                one_usage = message.get("usage")
                keys = ("input", "output", "cacheRead", "cacheWrite", "totalTokens")
                if not isinstance(one_usage, dict) or any(key not in one_usage for key in keys):
                    raise StratumError("Agent usage is incomplete")
                if any(type(one_usage[key]) not in (int, float) or one_usage[key] < 0 for key in keys):
                    raise StratumError("Agent usage is invalid")
                if one_usage["totalTokens"] != sum(one_usage[k] for k in keys[:-1]):
                    raise StratumError("Agent usage does not reconcile")
                messages.append(message)
    if not messages or messages[-1].get("stopReason") != "stop":
        raise StratumError("Agent did not finish a model response")
    usage = {key: sum((m.get("usage") or {}).get(key, 0) for m in messages)
             for key in ("input", "output", "cacheRead", "cacheWrite", "totalTokens")}
    costs = [((m.get("usage") or {}).get("cost") or {}).get("total", 0) for m in messages]
    if any(type(value) not in (int, float) or value < 0 for value in costs):
        raise StratumError("Agent cost is invalid")
    usage["estimated_cost_usd"] = sum(costs)
    return {"usage": usage, "provider_turns": len(messages), "tool_calls": tools}
