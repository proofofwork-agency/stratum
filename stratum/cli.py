"""JSON CLI and a small MCP surface for existing agent runtimes."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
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
    locate_cmd = sub.add_parser("locate", help="Bounded literal search in one fresh indexed file")
    locate_cmd.add_argument("scope")
    locate_cmd.add_argument("path")
    locate_cmd.add_argument("literal")
    locate_cmd.add_argument("--budget", type=int, default=4000)
    locate_cmd.add_argument("--context", type=int, default=2)
    locate_cmd.add_argument("--limit", type=int, default=5)
    prefetch_cmd = sub.add_parser("prefetch", help="Bounded source excerpts for one named indexed file")
    prefetch_cmd.add_argument("scope")
    prefetch_cmd.add_argument("path")
    prefetch_cmd.add_argument("query")
    prefetch_cmd.add_argument("--budget", type=int, default=2400)
    discover_cmd = sub.add_parser("discover", help="Find indexed declarations of a named symbol")
    discover_cmd.add_argument("scope")
    discover_cmd.add_argument("query")
    bundle_cmd = sub.add_parser("bundle", help="Read one indexed source and direct local imports")
    bundle_cmd.add_argument("scope")
    bundle_cmd.add_argument("path")
    bundle_cmd.add_argument("--budget", type=int, default=3500)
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
    code_checks = code.add_mutually_exclusive_group(required=True)
    code_checks.add_argument("--catalog", help="Parent-owned Python oracle catalog outside the project")
    code_checks.add_argument("--plan", help="Parent-owned Docker command cases outside the project")
    code.add_argument("--image", help="Docker image for --catalog; --plan owns its image")
    code.add_argument("--oracle-timeout", type=int, default=60)
    fix = sub.add_parser("fix", help="Repair a Python function with the parent-owned Docker oracle")
    fix.add_argument("objective")
    fix.add_argument("--root", required=True)
    fix.add_argument("--write", action="append", required=True)
    fix.add_argument("--run", required=True)
    fix.add_argument("--catalog", required=True, help="Parent-owned oracle catalog outside the project")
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
    fix.add_argument("--oracle-timeout", type=int, default=60)
    fix.add_argument("--image", default="python:3.12-slim")
    status = sub.add_parser("status", help="Inspect a historical coding-run receipt; does not rerun verification")
    status.add_argument("run")
    report = sub.add_parser('report', help='Show coding outcome, budgets and usage; unknown costs stay unknown')
    report.add_argument('run')
    promote = sub.add_parser("apply-candidate")
    promote.add_argument("run")
    sub.add_parser("serve")
    args = parser.parse_args()
    if args.action == "fix":
        from .oracle.fix import main as oracle_fix_main
        if args.semantic:
            parser.error("Semantic retrieval is unavailable for Docker oracle repair")
        forwarded = [args.objective, "--root", args.root, "--catalog", args.catalog,
                     "--run", args.run, "--db", args.db, "--meter", args.meter,
                     "--budget", str(args.budget), "--max-rounds", str(args.max_rounds),
                     "--max-response-bytes", str(args.max_response_bytes),
                     "--dependency-depth", str(args.dependency_depth),
                     "--edit-format", args.edit_format, "--timeout", str(args.timeout),
                     "--oracle-timeout", str(args.oracle_timeout), "--image", args.image]
        for path in args.write:
            forwarded.extend(["--write", path])
        for requirement in args.requirement:
            forwarded.extend(["--requirement", requirement])
        if args.model:
            forwarded.extend(["--model", args.model])
        if args.model_config:
            forwarded.extend(["--model-config", args.model_config])
        if args.total_input_budget is not None:
            forwarded.extend(["--total-input-budget", str(args.total_input_budget)])
        if args.failure_context:
            forwarded.append("--failure-context")
        raise SystemExit(oracle_fix_main(forwarded))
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
        elif args.action == "locate":
            from .locate import locate
            result = locate(store, args.scope, args.path, args.literal,
                            budget=args.budget, context=args.context, limit=args.limit)
        elif args.action == "prefetch":
            from .locate import prefetch
            result = prefetch(store, args.scope, args.path, args.query, budget=args.budget)
        elif args.action == "discover":
            from .locate import discover
            result = discover(store, args.scope, args.query)
        elif args.action == "bundle":
            from .locate import bundle
            result = bundle(store, args.scope, args.path, budget=args.budget)
        elif args.action == "ingest":
            with store.db:
                result = {"version": store.ingest(args.scope, args.uri, Path(args.file).read_text())}
        elif args.action == "workflow":
            result = Workflow(store, compiler).run(json.loads(Path(args.spec).read_text()), Path(args.root), args.run)
        elif args.action == "session":
            result = Session(compiler).run(json.loads(Path(args.spec).read_text()), Path(args.root), args.id)
        elif args.action == "code":
            if args.catalog:
                from .oracle.fix import _preflight
                from .oracle.docker_verify import _catalog
                image = args.image or "python:3.12-slim"
                root, catalog = _preflight(Path(args.root), Path(args.catalog), image, store.path.parent)
                verifier = [sys.executable, "-I", "-m", "stratum.oracle.docker_verify",
                            "--catalog", str(catalog), "--report", "{report}",
                            "--image", image, "--timeout", str(args.oracle_timeout)]
                min_tests = len(_catalog(catalog)["cases"])
                boundary = "docker_oracle_v1"
            else:
                from .oracle.docker_cases import preflight
                if args.image is not None:
                    raise StratumError("--image applies only to --catalog; --plan owns its image")
                root, plan, plan_data = preflight(Path(args.root), Path(args.plan), store.path.parent)
                verifier = [sys.executable, "-I", "-m", "stratum.oracle.docker_cases",
                            "--plan", str(plan), "--report", "{report}",
                            "--timeout", str(args.oracle_timeout)]
                min_tests = len(plan_data["cases"])
                boundary = "docker_cases_v1"
            if Path(args.spec).resolve(strict=True).is_relative_to(root):
                raise StratumError("Coding spec must be outside the project directory")
            if not 1 <= args.oracle_timeout <= 3600:
                raise StratumError("Oracle timeout must be 1..3600 seconds")
            spec = json.loads(Path(args.spec).read_text())
            if not isinstance(spec, dict):
                raise StratumError("Coding spec must be a JSON object")
            if type(spec.get("timeout", 180)) is not int or spec.get("timeout", 180) < args.oracle_timeout + 15:
                raise StratumError("Coding timeout must leave at least 15 seconds for Docker cleanup")
            if "agent_model" in spec:
                if "adapter" in spec or "agent" in spec:
                    raise StratumError("Agent mode cannot specify a second adapter or agent command")
                executable = shutil.which("bun")
                if not executable or Path(executable).resolve().is_relative_to(root):
                    raise StratumError("Installed Bun executable must be outside candidate source")
                agent_script = Path(__file__).with_name("omp_guarded.mjs")
                if not agent_script.is_file():
                    raise StratumError("Installed guarded OMP SDK script is missing")
                spec["agent"] = [executable, str(agent_script)]
                spec.setdefault("require_edit", True)
            else:
                adapter = spec.get("adapter")
                if not isinstance(adapter, list) or not adapter or not all(isinstance(part, str) for part in adapter):
                    raise StratumError("Coding adapter must be trusted argv")
                executable = shutil.which(adapter[0])
                if not executable or Path(executable).resolve().is_relative_to(root):
                    raise StratumError("Coding adapter executable must be outside candidate source")
                if "-m" in adapter and any(part.startswith("stratum.") for part in adapter):
                    if "-I" not in adapter[:adapter.index("-m")]:
                        raise StratumError("Installed Stratum module adapters require Python -I")
            spec["verifier"] = verifier
            spec["min_tests"] = min_tests
            spec["verification_boundary"] = boundary
            result = CodingRun(compiler).run(spec, root, args.run)
        elif args.action in {"status", "report"}:
            CodingRun(compiler)
            row = store.db.execute("SELECT state FROM coding_runs WHERE id=?", (args.run,)).fetchone()
            if not row:
                raise StratumError("Unknown coding run")
            result = {**json.loads(row[0]), "historical_record": True, "freshness": "not_revalidated"}
            if args.action == 'report':
                result = coding_report(result)
        elif args.action == "apply-candidate":
            row = store.db.execute("SELECT state FROM coding_runs WHERE id=?", (args.run,)).fetchone()
            if not row or json.loads(row[0]).get("verification_boundary") not in {"docker_oracle_v1", "docker_cases_v1"}:
                raise StratumError("Only a candidate verified by a parent-owned Docker oracle can be applied")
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
