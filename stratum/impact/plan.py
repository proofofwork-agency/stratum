"""Experimental, deterministic unittest ordering from explicit changed paths.

Test discovery imports test modules, so use this only on trusted repositories.
The planner does not run test methods or replace full-suite verification. Static
imports suggest priority, not safety; every discovered test remains in the plan.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import inspect
import json
from pathlib import Path
import sys
import unittest


SCHEMA = "stratum.test-plan/1"


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_path(root: Path, name: str) -> Path:
    if not name or "\\" in name or Path(name).is_absolute() or Path(name).as_posix() != name:
        raise ValueError(f"Invalid changed path: {name!r}")
    path = root / name
    if any(part in ("", ".", "..") for part in Path(name).parts):
        raise ValueError(f"Invalid changed path: {name!r}")
    if not path.resolve().is_relative_to(root) or not path.is_file() or path.is_symlink():
        raise ValueError(f"Changed path is missing or outside repository: {name!r}")
    return path


def test_directory(root: Path, name: str) -> Path:
    path = root / name
    if (not name or Path(name).is_absolute() or Path(name).as_posix() != name
            or any(part in ("", ".", "..") for part in Path(name).parts)
            or not path.is_dir() or path.is_symlink()
            or not path.resolve().is_relative_to(root)):
        raise ValueError("Test directory is missing or outside repository")
    return path


def module_name(path: str) -> str | None:
    if not path.endswith(".py"):
        return None
    parts = list(Path(path).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) if parts else None


def imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_bytes(), filename=str(path))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def flatten(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def build_plan(repo: Path, changed: list[str], tests_dir: str = "tests") -> dict:
    root = repo.resolve(strict=True)
    if not changed:
        raise ValueError("At least one changed path is required")
    normalized = sorted(set(changed))
    changed_hashes = {name: sha256(source_path(root, name).read_bytes()) for name in normalized}
    modules = {m for name in normalized if (m := module_name(name))}
    tests_root = test_directory(root, tests_dir)
    loader = unittest.TestLoader()
    sys.path.insert(0, str(root))
    try:
        suite = loader.discover(str(tests_root), pattern="test_*.py")
    finally:
        sys.path.pop(0)
    if loader.errors:
        raise ValueError("Test discovery failed:\n" + "\n".join(loader.errors))
    discovered = list(flatten(suite))
    if not discovered or any(not isinstance(test, unittest.TestCase) for test in discovered):
        raise ValueError("No complete unittest universe discovered")
    ids = [test.id() for test in discovered]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate test identifiers in discovered suite")
    files = {}
    entries = []
    for test in discovered:
        test_file = Path(inspect.getsourcefile(test.__class__) or "").resolve()
        if not test_file.is_file() or not test_file.is_relative_to(tests_root.resolve()):
            raise ValueError(f"Unmapped test source: {test.id()}")
        relative = test_file.relative_to(root).as_posix()
        if relative not in files:
            files[relative] = {"sha256": sha256(test_file.read_bytes()), "imports": imports(test_file)}
        matched = sorted(modules & files[relative]["imports"])
        if relative in changed_hashes:
            tier, reason = "changed_test_file", {"kind": "changed_test_source", "path": relative}
        elif matched:
            tier, reason = "static_import", {"kind": "direct_static_import", "modules": matched}
        else:
            tier, reason = "unknown", {"kind": "no_direct_static_import", "coverage": "unknown"}
        entries.append({"id": test.id(), "test_file": relative, "tier": tier, "reason": reason})
    tier_order = {"changed_test_file": 0, "static_import": 1, "unknown": 2}
    entries.sort(key=lambda row: (tier_order[row["tier"]], row["id"]))
    if len(entries) != len(discovered) or set(row["id"] for row in entries) != set(ids):
        raise AssertionError("Test plan lost a discovered test")
    plan = {"schema": SCHEMA, "tests_dir": tests_dir, "changed_sha256": changed_hashes,
            "test_source_sha256": {name: info["sha256"] for name, info in sorted(files.items())},
            "test_count": len(entries), "ordered_tests": entries,
            "full_suite_required": True,
            "boundary": "Static imports only; unknown tests remain in the plan. Run the full suite as oracle."}
    plan["plan_sha256"] = sha256(canonical(plan))
    return plan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--tests-dir", default="tests")
    parser.add_argument("--changed", action="append", required=True, metavar="RELATIVE_PATH")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    plan = build_plan(args.repo, args.changed, args.tests_dir)
    rendered = json.dumps(plan, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(rendered)
    else:
        print(rendered, end="")


if __name__ == "__main__":
    main()
