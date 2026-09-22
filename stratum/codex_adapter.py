"""Optional existing-login CLI transport for JSON-only inference experiments.

Uses the CLI's supported login, never opens credential files. This is NOT a raw
model API: reported tokens include CLI instructions/framing. Rejects tool use so
the model cannot secretly supplement the supplied evidence in comparisons.
"""
import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from .core import StratumError, dump
from .workflow import command
from .compact import LocalIds


def infer(packet, *, executable="codex", timeout=180, model=None, compact_ids=False):
    if type(compact_ids) is not bool:
        raise StratumError('compact_ids must be a boolean')
    codec = LocalIds(packet) if compact_ids else None
    cli = shutil.which(executable)
    if not cli:
        raise StratumError("Codex CLI not installed")
    prompt = ("This is a bounded inference experiment. Use only the following JSON request. "
              "Do not inspect files, execute commands, use tools, call other agents, or ask questions. "
              "Return exactly one JSON object following its response protocol, without Markdown.\n" + dump(codec.packet if codec else packet))
    argv = [cli, "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
            "--sandbox", "read-only", "--json", "-c", 'approval_policy="never"',
            "-c", 'web_search="disabled"', "-"]
    if model:
        argv[-1:-1] = ["--model", model]
    argv[-1:-1] = ["-c", 'model_reasoning_effort="medium"']
    with tempfile.TemporaryDirectory(prefix="stratum-inference-") as folder:
        raw = command(argv, Path(folder), timeout, prompt)
    if raw["exit_code"] or raw["timed_out"] or raw["output_limit_exceeded"]:
        raise StratumError("CLI inference failed; " + dump({"exit_code": raw["exit_code"], "timed_out": raw["timed_out"],
                                                          "stderr_tail": raw["stderr"][-1500:], "events_tail": raw["stdout"][-2000:]}))
    messages, usage = [], []
    event_types = {"thread.started", "turn.started", "item.started", "item.updated", "item.completed", "turn.completed", "turn.failed", "error"}
    for line in raw["stdout"].splitlines():
        try:
            event = json.loads(line)
        except ValueError as exc:
            raise StratumError("Malformed CLI JSON event") from exc
        if not isinstance(event, dict) or event.get("type") not in event_types:
            raise StratumError("Unsupported CLI event; evidence-only evaluation cannot be established")
        item = event.get("item", {})
        if not isinstance(item, dict) or (event["type"].startswith("item.") and not item):
            raise StratumError("Malformed CLI item")
        if item and item.get("type") not in {"reasoning", "agent_message"}:
            raise StratumError("CLI attempted a tool action; evidence-only evaluation invalid")
        if event.get("type") == "item.completed" and item.get("type") == "agent_message":
            messages.append(item.get("text", ""))
        if event.get("type") == "turn.completed":
            usage.append(event.get("usage"))
        if event.get("type") in {"error", "turn.failed"}:
            raise StratumError("CLI reported failed inference: " + dump(event))
    if not messages or len(usage) != 1:
        raise StratumError("Expected one completed inference turn with an answer")
    reported = usage[0]
    if (not isinstance(reported, dict) or any(type(reported.get(key)) is not int or reported[key] < 0
                                            for key in ("input_tokens", "output_tokens"))):
        raise StratumError("CLI completion has missing or invalid usage")
    if "cached_input_tokens" in reported and (type(reported["cached_input_tokens"]) is not int
                                               or not 0 <= reported["cached_input_tokens"] <= reported["input_tokens"]):
        raise StratumError("Invalid CLI cached input usage")
    try:
        answer = json.loads(messages[-1])
    except (ValueError, TypeError) as exc:
        raise StratumError("CLI answer is not JSON") from exc
    if not isinstance(answer, dict):
        raise StratumError("CLI answer must be a JSON object")
    if codec:
        try:
            answer = codec.restore(answer)
        except StratumError as exc:
            raise StratumError(str(exc) + '; CLI reported usage=' + dump(reported)) from None
    answer["usage"] = {"source": "codex_cli_reported", "raw": usage[0], "cli_turns": 1,
                       "provider_requests": None, "billed_cost_usd": None,
                       "requested_model": model, "reasoning_effort": "medium",
                       "includes_cli_overhead": True, "latency_ms": raw["latency_ms"]}
    if codec:
        answer['usage']['transport'] = codec.stats
    return answer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--executable", default="codex")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--model")
    parser.add_argument("--compact-ids", action='store_true')
    args = parser.parse_args()
    try:
        data = sys.stdin.buffer.read(2_000_001)
        if len(data) > 2_000_000:
            raise StratumError("Inference request exceeds 2 MB")
        packet = json.loads(data)
        print(dump(infer(packet, executable=args.executable, timeout=args.timeout, model=args.model, compact_ids=args.compact_ids)))
    except (StratumError, ValueError, OSError) as exc:
        print(dump({"error": str(exc)}), file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
