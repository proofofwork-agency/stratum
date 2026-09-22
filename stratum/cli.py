"""JSON CLI and a small MCP surface for existing agent runtimes."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .compiler import Compiler
from .core import Meter, StratumError, dump
from .store import Store
from .workflow import Workflow
from .session import Session
from .coding import CodingRun
from .accounting import coding_report


TOOLS = [
    {"name": "stratum_research", "description": "Run local search, fresh reads and bounded evidence compilation in one call. Explicit source scopes required.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "scopes": {"type": "array", "items": {"type": "string"}}, "budget": {"type": "integer", "minimum": 1}}, "required": ["query", "scopes"], "additionalProperties": False}},
    {"name": "stratum_expand", "description": "Expand a fresh evidence reference to its original indexed lines.",
     "inputSchema": {"type": "object", "properties": {"ref": {"type": "string"}, "start": {"type": "integer"}, "end": {"type": "integer"}, "budget": {"type": "integer", "minimum": 1}}, "required": ["ref"], "additionalProperties": False}},
]


def serve(store: Store, compiler: Compiler):
    """MCP JSON-RPC over newline-delimited stdio; configuration stays in the CLI."""
    for line in sys.stdin:
        msg = None
        try:
            msg = json.loads(line)
            if not isinstance(msg, dict):
                raise StratumError("Request must be an object")
            if "id" not in msg:
                continue
            method = msg.get("method")
            params = msg.get("params", {})
            if not isinstance(params, dict):
                raise StratumError("JSON-RPC params must be an object")
            if method == "initialize":
                result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                          "serverInfo": {"name": "stratum", "version": "0.1.0"}}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                args = params.get("arguments", {})
                name = params.get("name")
                try:
                    if name == "stratum_research":
                        if set(args) - {"query", "scopes", "budget"}:
                            raise StratumError("Unknown research argument")
                        packet = compiler.research(**args)
                        # Send the bounded request; metrics stay in the local ledger.
                        value = packet["request"]
                    elif name == "stratum_expand":
                        value = compiler.expand(**args)
                    else:
                        raise StratumError("Unknown tool")
                    result = {"content": [{"type": "text", "text": dump(value)}], "isError": False}
                except (StratumError, KeyError, TypeError) as exc:
                    result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
            else:
                print(dump({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "Method not found"}}), flush=True)
                continue
            print(dump({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
        except (ValueError, KeyError, TypeError) as exc:
            print(dump({"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
                        "error": {"code": -32602, "message": str(exc)}}), flush=True)


def main():
    parser = argparse.ArgumentParser(prog="stratum")
    parser.add_argument("--db", default=".stratum/state.sqlite")
    parser.add_argument("--meter", default="utf8_bytes")
    parser.add_argument("--semantic", action="store_true", help="Use previously prepared local embeddings; does not download")
    sub = parser.add_subparsers(dest="action", required=True)
    idx = sub.add_parser("index")
    idx.add_argument("scope")
    idx.add_argument("root")
    idx.add_argument("--include", action="append")
    embed = sub.add_parser("embed", help="Explicitly download local embedding model and prepare an indexed scope")
    embed.add_argument("--scope", action="append", required=True)
    embed.add_argument("--max-chunks", type=int, default=5000)
    ask = sub.add_parser("research")
    ask.add_argument("query")
    ask.add_argument("--scope", action="append", required=True)
    ask.add_argument("--budget", type=int, default=8000)
    ask.add_argument("--task", default="")
    ask.add_argument("--no-refresh", action="store_true")
    ask.add_argument("--request-only", action="store_true")
    expand = sub.add_parser("expand")
    expand.add_argument("ref")
    expand.add_argument("--budget", type=int, default=8000)
    expand.add_argument("--start", type=int)
    expand.add_argument("--end", type=int)
    expand.add_argument("--scope", action="append")
    ingest = sub.add_parser("ingest")
    ingest.add_argument("scope")
    ingest.add_argument("uri")
    ingest.add_argument("file")
    flow = sub.add_parser("workflow")
    flow.add_argument("spec")
    flow.add_argument("--root", default=".")
    flow.add_argument("--run", required=True)
    session = sub.add_parser("session")
    session.add_argument("spec")
    session.add_argument("--root", default=".")
    session.add_argument("--id", required=True)
    code = sub.add_parser("code")
    code.add_argument("spec")
    code.add_argument("--root", required=True)
    code.add_argument("--run", required=True)
    fix = sub.add_parser("fix", help="Run the coding harness with an explicit writable surface and verifier")
    fix.add_argument("objective")
    fix.add_argument("--root", required=True)
    fix.add_argument("--write", action="append", required=True)
    fix.add_argument("--run", required=True)
    fix.add_argument("--requirement", action="append", default=[])
    fix.add_argument("--model", help="Model for the existing-login Codex transport")
    fix.add_argument("--model-config", help="Explicit JSON HTTP adapter config; overrides the CLI transport")
    fix.add_argument("--budget", type=int, default=12000)
    fix.add_argument("--max-rounds", type=int, default=3)
    fix.add_argument("--total-input-budget", type=int)
    fix.add_argument("--max-response-bytes", type=int, default=64000)
    fix.add_argument("--dependency-depth", type=int, choices=[0,1,2], default=1)
    fix.add_argument("--edit-format", choices=['substring','unified'], default='substring', help='Experimental unified hunks require visible source lines')
    fix.add_argument("--failure-context", action='store_true', help='Experimental retrieval from versioned verification locations')
    fix.add_argument("--timeout", type=int, default=200)
    fix.add_argument("--verify", nargs=argparse.REMAINDER, required=True, help="Trusted verifier argv, last option; include {report}")
    status = sub.add_parser("status", help="Inspect a historical coding-run receipt; does not rerun verification")
    status.add_argument("run")
    report = sub.add_parser('report', help='Show coding outcome, budgets and usage; unknown costs stay unknown')
    report.add_argument('run')
    promote = sub.add_parser("apply-candidate")
    promote.add_argument("run")
    sub.add_parser("serve")
    args = parser.parse_args()
    store = Store(args.db)
    try:
        retriever = None
        if args.semantic or args.action == "embed":
            from .semantic import HybridRetriever
            retriever = HybridRetriever(store, allow_download=args.action == "embed")
        compiler = Compiler(store, Meter(args.meter), retriever)
        if args.action == "index":
            result = store.index(args.scope, args.root, include=args.include)
        elif args.action == "embed":
            result = retriever.prepare(args.scope, args.max_chunks)
        elif args.action == "research":
            result = compiler.research(args.query, args.scope, args.budget, args.task, refresh=not args.no_refresh)
            if args.request_only:
                result = result["request"]
        elif args.action == "expand":
            result = compiler.expand(args.ref, args.budget, args.start, args.end, args.scope)
        elif args.action == "ingest":
            with store.db:
                result = {"version": store.ingest(args.scope, args.uri, Path(args.file).read_text())}
        elif args.action == "workflow":
            result = Workflow(store, compiler).run(json.loads(Path(args.spec).read_text()), Path(args.root), args.run)
        elif args.action == "session":
            result = Session(compiler).run(json.loads(Path(args.spec).read_text()), Path(args.root), args.id)
        elif args.action == "code":
            result = CodingRun(compiler).run(json.loads(Path(args.spec).read_text()), Path(args.root), args.run)
        elif args.action == "fix":
            adapter = [sys.executable, "-m", "stratum.codex_adapter"]
            if args.model:
                adapter.extend(["--model", args.model])
            if args.model_config:
                adapter = [sys.executable, "-m", "stratum.model", str(Path(args.model_config).resolve())]
            spec = {"objective": args.objective, "writable": args.write, "requirements": args.requirement,
                    "adapter": adapter, "verifier": args.verify, "budget": args.budget,
                    "max_rounds": args.max_rounds, "timeout": args.timeout}
            spec.update(max_response_bytes=args.max_response_bytes, dependency_depth=args.dependency_depth)
            spec.update(edit_format=args.edit_format, failure_context=args.failure_context)
            if args.total_input_budget is not None:
                spec['total_input_budget'] = args.total_input_budget
            result = CodingRun(compiler).run(spec, Path(args.root), args.run)
        elif args.action in {"status", "report"}:
            CodingRun(compiler)
            row = store.db.execute("SELECT state FROM coding_runs WHERE id=?", (args.run,)).fetchone()
            if not row:
                raise StratumError("Unknown coding run")
            result = {**json.loads(row[0]), "historical_record": True, "freshness": "not_revalidated"}
            if args.action == 'report':
                result = coding_report(result)
        elif args.action == "apply-candidate":
            result = CodingRun(compiler).promote(args.run)
        else:
            serve(store, compiler)
            return
        print(dump(result))
        if isinstance(result, dict) and result.get("status") == "failed":
            raise SystemExit(1)
        if args.action in {"code", "fix"} and result.get("status") not in {"verified_candidate", "already_passes", "applied"}:
            raise SystemExit(1)
    except (StratumError, OSError, ValueError) as exc:
        print(dump({"error": str(exc)}), file=sys.stderr)
        raise SystemExit(2)
    finally:
        store.close()


if __name__ == "__main__":
    main()
