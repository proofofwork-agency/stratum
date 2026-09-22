"""Reproducible development retrieval benchmark. Not an LLM outcome benchmark."""

import argparse
import json
from pathlib import Path
import statistics
import subprocess
import time

from stratum.compiler import Compiler, POLICY
from stratum.core import Meter, digest, dump
from stratum.store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="evals/results.json")
    parser.add_argument("--db", default=".stratum/research.sqlite")
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    ds = project.parent
    repos = {"pi": (ds / "pi", []), "omp": (ds / "oh-my-pi", []),
             "dsh": (ds / "deepseek-harness", []),
             "reporecall": (ds.parent / "idea", ["src"]),
             "relay": (ds.parent / "agenttalk/contextrelay", ["src"]),
             "refinery": (ds.parent / "refinery", [".claude"]),
             "pfs": (ds.parent / "pfs", [".claude"]),
             "borderly": (ds.parent / "borderly-customs-insights", [".claude"])}
    cases_path = project / "evals/cases.json"
    cases = json.loads(cases_path.read_text())
    store = Store(args.db)
    meter = Meter("cl100k_base")
    compiler = Compiler(store, meter)
    inventory = {}
    for scope, (root, includes) in repos.items():
        start = time.monotonic()
        stats = store.index(scope, root, include=includes)
        rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
        inventory[scope] = {**stats, "head": rev, "include": includes, "snapshot": store.snapshot([scope]),
                            "index_seconds": round(time.monotonic()-start, 2)}
        print(dump({"indexed": scope, "files": stats["files"], "seconds": inventory[scope]["index_seconds"]}), flush=True)
    results = []
    for case in cases:
        packet = compiler.research(case["query"], [case["scope"]], 3000, refresh=False)
        evidence = packet["request"]["evidence"]
        expected_source = (repos[case["scope"]][0] / case["expected_path"]).read_text()
        # Baseline has the same policy/query/response envelope and the entire oracle
        # file. No directory listing or hypothetical multi-turn savings are added.
        baseline = {**packet["request"], "evidence": [{"path": case["expected_path"], "text": expected_source}]}
        full_tokens = meter.value(baseline)
        got_path = any(e["path"] == case["expected_path"] for e in evidence)
        got_fact = any(e["path"] == case["expected_path"] and case["required_text"] in e["text"] for e in evidence)
        results.append({"id": case["id"], "scope": case["scope"], "path_hit": got_path,
                        "required_span_hit": got_fact, "compiled_tokens": packet["stats"]["units"],
                        "oracle_file_tokens": full_tokens, "reduction": round(1-packet["stats"]["units"]/full_tokens, 4),
                        "selected": len(evidence), "paths": sorted({e["path"] for e in evidence}),
                        "request_hash": packet["request_hash"], "latency_ms": packet["stats"]["latency_ms"]})
        results[-1]["local_source_bytes_read"] = packet["stats"]["local_bytes_read"]
        print(dump(results[-1]), flush=True)
    report = {"schema": 1, "kind": "development_retrieval_not_end_to_end", "meter": meter.name,
              "implementation_hashes": {name: digest((project / "stratum" / name).read_bytes()) for name in ("store.py", "compiler.py", "core.py")},
              "cases_hash": digest(cases_path.read_bytes()), "cases": results, "inventory": inventory,
              "summary": {"path_hits": sum(r["path_hit"] for r in results), "span_hits": sum(r["required_span_hit"] for r in results),
                          "total": len(results), "median_context_reduction": statistics.median(r["reduction"] for r in results),
                          "model_calls": 0, "provider_billed_tokens": None, "task_correctness": None},
              "limitations": ["Known-symbol development queries authored after repository inspection; not held-out.",
                              "One annotated required span per case is not complete evidence recall.",
                              "Oracle whole-file baseline; current harnesses can already select smaller excerpts.",
                              "Token counts use cl100k_base on owned JSON, not provider framing or billing.",
                              "Local refresh hashing cost is separate from warm query latency.",
                              "No model answers or implementation outcomes evaluated."]}
    Path(args.output).write_text(json.dumps(report, indent=2)+"\n")
    print(dump(report["summary"]))
    store.close()


if __name__ == "__main__":
    main()
