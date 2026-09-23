"""Run the coding loop with the parent-owned Docker oracle for Python functions."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

from stratum.coding import CodingRun
from stratum.compiler import Compiler
from stratum.core import Meter, StratumError, dump
from stratum.oracle.docker_verify import _catalog
from stratum.store import Store


def _preflight(root: Path, catalog: Path, image: str, home: Path) -> tuple[Path, Path]:
    root = root.resolve(strict=True)
    catalog = catalog.resolve(strict=True)
    if not root.is_dir() or catalog.is_relative_to(root):
        raise StratumError("The catalog must be outside the project directory")
    _catalog(catalog)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/@:-]*", image):
        raise StratumError("Invalid Docker image name")
    docker = shutil.which("docker")
    if not docker or Path(docker).resolve().is_relative_to(root):
        raise StratumError("A trusted Docker executable is required before a model call")
    home.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    with tempfile.NamedTemporaryFile(mode="w", dir=home, prefix=".stratum-docker-probe-",
                                     delete=False) as stream:
        stream.write(token)
        marker = Path(stream.name)
    try:
        marker.chmod(0o644)
        try:
            probe = subprocess.run(
                [docker, "run", "--rm", "--pull=never", "--network=none", "--read-only",
                 "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
                 "--mount", f"type=bind,src={marker},dst=/probe,readonly",
                 image, "python", "-I", "-c", "from pathlib import Path; print(Path('/probe').read_text())"],
                capture_output=True, text=True, timeout=20,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise StratumError("Docker candidate mount preflight failed before model call") from exc
        if probe.returncode or probe.stdout.strip() != token:
            raise StratumError("Docker candidate mount preflight failed before model call")
    finally:
        marker.unlink(missing_ok=True)
    return root, catalog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("objective")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True,
                        help="Parent-owned module/function/cases JSON outside the project")
    parser.add_argument("--write", action="append", required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--db", type=Path, default=Path(".stratum/state.sqlite"))
    parser.add_argument("--meter", default="utf8_bytes")
    parser.add_argument("--requirement", action="append", default=[])
    provider = parser.add_mutually_exclusive_group()
    provider.add_argument("--model")
    provider.add_argument("--model-config", type=Path)
    parser.add_argument("--budget", type=int, default=12000)
    parser.add_argument("--max-rounds", type=int, default=3)
    parser.add_argument("--total-input-budget", type=int)
    parser.add_argument("--max-response-bytes", type=int, default=64000)
    parser.add_argument("--dependency-depth", type=int, choices=[0, 1, 2], default=1)
    parser.add_argument("--edit-format", choices=["substring", "unified"], default="substring")
    parser.add_argument("--failure-context", action="store_true")
    parser.add_argument("--timeout", type=int, default=200)
    parser.add_argument("--oracle-timeout", type=int, default=60)
    parser.add_argument("--image", default="python:3.12-slim")
    args = parser.parse_args(argv)
    try:
        if not 1 <= args.oracle_timeout <= 3600:
            raise StratumError("Oracle timeout must be 1..3600 seconds")
        if args.timeout < args.oracle_timeout + 15:
            raise StratumError("Coding timeout must leave at least 15 seconds for Docker cleanup")
        root, catalog = _preflight(args.root, args.catalog, args.image, args.db.absolute().parent)
        if args.model_config and args.model_config.resolve(strict=True).is_relative_to(root):
            raise StratumError("Model configuration must be outside the project directory")
        adapter = [sys.executable, "-I", "-m", "stratum.codex_adapter",
                   "--model", args.model or "gpt-6-sol"]
        if args.model_config:
            adapter = [sys.executable, "-I", "-m", "stratum.model",
                       str(args.model_config.resolve(strict=True))]
        verifier = [sys.executable, "-I", "-m", "stratum.oracle.docker_verify",
                    "--catalog", str(catalog), "--report", "{report}",
                    "--image", args.image, "--timeout", str(args.oracle_timeout)]
        spec = {"objective": args.objective, "writable": args.write,
                "requirements": args.requirement, "adapter": adapter,
                "verifier": verifier, "budget": args.budget,
                "verification_boundary": "docker_oracle_v1",
                "max_rounds": args.max_rounds, "timeout": args.timeout,
                "max_response_bytes": args.max_response_bytes,
                "dependency_depth": args.dependency_depth,
                "edit_format": args.edit_format,
                "failure_context": args.failure_context,
                "min_tests": len(_catalog(catalog)["cases"])}
        if args.total_input_budget is not None:
            spec["total_input_budget"] = args.total_input_budget
        store = Store(args.db)
        try:
            result = CodingRun(Compiler(store, Meter(args.meter))).run(spec, root, args.run)
        finally:
            store.close()
        print(dump(result))
        return 0 if result.get("status") in {"verified_candidate", "already_passes", "applied"} else 1
    except (StratumError, OSError, ValueError) as exc:
        print(dump({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
