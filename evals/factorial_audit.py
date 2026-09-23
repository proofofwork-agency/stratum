"""Audit a frozen factorial study without executing a model or changing runs."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from stratum.core import digest, dump


def audit(directory: Path, *, check_source: bool = False) -> dict:
    protocol = json.loads((directory / "protocol.json").read_text())
    results = json.loads((directory / "results.json").read_text())
    definition = protocol["definition"]
    if digest(dump(definition)) != protocol["definition_hash"]:
        raise ValueError("Frozen protocol definition hash is invalid")
    if check_source:
        from evals.factorial import hashes
        if hashes() != definition["source_hashes"]:
            raise ValueError("Current source differs from the frozen study")
    tasks = [task["id"] for task in definition["tasks"]]
    arms = definition["arms"]
    expected = {(task, arm) for task in tasks for arm in arms}
    if results["protocol_hash"] != protocol["definition_hash"]:
        raise ValueError("Result protocol hash does not match the frozen definition")
    seen: set[tuple[str, str]] = set()
    rows = results["runs"]
    for row in rows:
        key = (row["task"], row["arm"])
        if key not in expected or key in seen:
            raise ValueError(f"Unknown or duplicate task-arm row: {key}")
        seen.add(key)
        if row["order_position"] not in (1, 2, 3, 4):
            raise ValueError(f"Invalid order position: {key}")
        recorded = json.loads((directory / f"{key[0]}-{key[1]}" / "result.json").read_text())
        if recorded["summary"] != row:
            raise ValueError(f"Aggregate and per-run summary differ: {key}")
        receipts = row["usage_receipts"]
        if len(receipts) != row["calls"]:
            raise ValueError(f"Call and usage-receipt counts differ: {key}")
        known = []
        for receipt in receipts:
            if not isinstance(receipt, dict):
                continue
            i, o = receipt.get("input_tokens"), receipt.get("output_tokens")
            if type(i) is int and type(o) is int and i >= 0 and o >= 0:
                known.append(i + o)
        total = sum(known) if len(known) == len(receipts) else None
        if row["usage"]["total_tokens"] != total:
            raise ValueError(f"Summarized token total disagrees with receipts: {key}")
        if total is not None and row["usage"]["input_tokens"] + row["usage"]["output_tokens"] != total:
            raise ValueError(f"Input/output token arithmetic disagrees: {key}")
    by_arm = {}
    for arm in arms:
        selected = [r for r in rows if r["arm"] == arm]
        known_totals = [r["usage"]["total_tokens"] for r in selected
                        if r["usage"]["total_tokens"] is not None]
        missing_usage = sum(r["usage"]["total_tokens"] is None for r in selected)
        by_arm[arm] = {
            "recorded": len(selected), "successes": sum(r["success"] for r in selected),
            "calls": sum(r["calls"] for r in selected),
            "statuses": dict(sorted(Counter(r["status"] for r in selected).items())),
            "known_token_subtotal": sum(known_totals),
            "all_attempt_tokens": None if missing_usage else sum(known_totals),
            "missing_usage_rows": missing_usage,
            "elapsed_seconds": round(sum(r["elapsed_seconds"] for r in selected), 3),
        }
    pending = sorted(expected - seen)
    usage_complete = all(not arm["missing_usage_rows"] for arm in by_arm.values())
    return {
        "schema": "stratum.factorial-audit/1",
        "protocol_hash": protocol["definition_hash"],
        "planned_rows": len(expected), "recorded_rows": len(rows),
        "complete": not pending and len(rows) == len(expected),
        "reported_usage_complete": usage_complete and not pending,
        "pending": [f"{task}-{arm}" for task, arm in pending],
        "arms": by_arm,
        "runs": [{"task": r["task"], "arm": r["arm"], "status": r["status"],
                  "success": r["success"], "calls": r["calls"],
                  "reported_tokens": r["usage"]["total_tokens"],
                  "elapsed_seconds": r["elapsed_seconds"]} for r in rows],
        "default_change_assessed": False,
        "default_change_note": "Requires a complete, uncontaminated matched study, complete all-attempt usage, zero paired success losses and >=10% lower tokens per success; not inferred from this audit alone.",
        "boundary": "Reported CLI usage only; null receipts remain unknown. No per-call dollar billing or controlled cache conditions.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-complete", action="store_true")
    parser.add_argument("--check-source", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = audit(args.input, check_source=args.check_source)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"factorial audit failed: {exc}", file=sys.stderr)
        return 2
    rendered = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end="")
    return 0 if not args.require_complete or report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
