"""Generated cross-domain stress cases; no live model or claimed task accuracy.

These are newly authored synthetic checks, not a public held-out benchmark. Freeze
the compiler hash in the report and retain failures rather than tune this corpus.
"""

import argparse
import json
from pathlib import Path
import random
import tempfile

from stratum.compiler import Compiler
from stratum.core import Meter, digest, dump
from stratum.store import Store


def cases(seed=78123):
    rng = random.Random(seed)
    result = []
    paraphrases = [
        ("Can I get money back after an accidental purchase?", "Unintended orders qualify for reimbursement within fourteen days."),
        ("Who fixes a password I forgot?", "Credential restoration belongs to the identity operations team."),
        ("Can a parcel be sent abroad?", "International deliveries cover every member nation of the European Union."),
        ("What happens when a paid plan ends?", "Subscription expiration converts the account into a read-only archive."),
        ("Do workers get days off after having a baby?", "Employees receive sixteen weeks of parental leave."),
        ("May I remove all information about myself?", "Personal data erasure requests are fulfilled within thirty days."),
    ]
    for n, (query, fact) in enumerate(paraphrases):
        result.append({"id": f"paraphrase-{n}", "family": "semantic_paraphrase", "query": query,
                       "docs": {"policy": fact, "noise": "Welcome to the help center. Read our product overview."}, "fact": fact})
    for n in range(6):
        symbol = f"resolveAmberLimit{rng.randrange(100000, 999999)}"
        value = str(rng.randrange(10, 900))
        text = "\n".join(f"def unrelated_{i}(value):\n    return value + {i}\n" for i in range(60))
        text += f"\ndef {symbol}():\n    return {value}\n"
        result.append({"id": f"symbol-{n}", "family": "exact_code_symbol", "query": f"{symbol} return limit",
                       "docs": {"limits.py": text}, "fact": f"return {value}"})
    for n in range(6):
        identifier = f"POLICY_QUARTZ_{rng.randrange(100000, 999999)}"
        result.append({"id": f"revision-{n}", "family": "corrected_snapshot", "query": identifier,
                       "before": f"{identifier} reimbursement_window = 90 days",
                       "docs": {"policy": f"{identifier} reimbursement_window = 14 days"},
                       "fact": "reimbursement_window = 14 days", "forbidden": "90 days"})
    for n in range(6):
        identifier = f"NEEDLE_CORAL_{rng.randrange(100000, 999999)}"
        result.append({"id": f"wide-{n}", "family": "oversized_single_line", "query": identifier,
                       "docs": {"export.json": json.dumps({"filler": "irrelevant " * 10000, identifier: "decisive-exception"})},
                       "fact": "decisive-exception"})
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="evals/synthetic-v1.json")
    parser.add_argument("--semantic", action="store_true")
    args = parser.parse_args()
    dataset = cases()
    results = []
    with tempfile.TemporaryDirectory(prefix="stratum-stress-") as temp:
        store = Store(Path(temp) / "state.sqlite")
        retriever = None
        if args.semantic:
            from stratum.semantic import HybridRetriever
            retriever = HybridRetriever(store, allow_download=True, cache_dir=Path(".stratum/models"))
        compiler = Compiler(store, Meter("cl100k_base"), retriever)
        for case in dataset:
            scope = case["id"]
            old_ref = None
            with store.db:
                if "before" in case:
                    store.ingest(scope, "policy", case["before"])
            if "before" in case:
                old = compiler.research(case["query"], [scope], 1800)
                old_ref = old["request"]["evidence"][0]["ref"]
                compiler.remember(scope, "previous_window", "90 days", [old_ref])
            with store.db:
                for uri, text in case["docs"].items():
                    store.ingest(scope, uri, text)
            if retriever:
                retriever.prepare([scope])
            packet = compiler.research(case["query"], [scope], 1800, task=scope)
            evidence = "\n".join(e["text"] for e in packet["request"]["evidence"])
            forbidden = case.get("forbidden")
            results.append({"id": scope, "family": case["family"], "required_fact_hit": case["fact"] in evidence,
                            "obsolete_fact_absent": forbidden not in dump(packet["request"]) if forbidden else None,
                            "old_decision_invalidated": "previous_window" in packet["request"]["invalidated_decisions"] if old_ref else None,
                            "status": packet["status"], "input_tokens": packet["stats"]["units"],
                            "within_budget": packet["stats"]["units"] <= 1800,
                            "retrieval": packet["stats"]["retrieval"],
                            "request_hash": packet["request_hash"]})
        store.close()
    family_results = {}
    for family in sorted({r["family"] for r in results}):
        group = [r for r in results if r["family"] == family]
        family_results[family] = {"required_fact_hits": sum(r["required_fact_hit"] for r in group), "total": len(group)}
    source = Path(__file__).resolve().parents[1] / "stratum/compiler.py"
    report = {"kind": "synthetic_retrieval_stress_not_live_quality", "dataset_hash": digest(dump(dataset)),
              "compiler_hash": digest(source.read_bytes()), "meter": "cl100k_base", "families": family_results,
              "backend": "hybrid" if args.semantic else "lexical",
              "cases": results, "provider_calls": 0, "task_correctness": None,
              "limitations": ["Synthetic cases authored for stress testing, not a held-out public benchmark.",
                              "Required fact presence does not verify model reasoning or prompt-injection resistance.",
                              "No model was asked to answer these questions; abstention is retrieval status only."]}
    Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
    print(dump(family_results))


if __name__ == "__main__":
    main()
