"""Grade a new edit independently of earlier session outcomes."""
from __future__ import annotations

import hashlib
from pathlib import Path


def manifest(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()
            and ".stratum" not in p.relative_to(root).parts}


def edit_grade(before: dict[str, str], candidate: dict[str, str],
               target: str, expected_sha256: str) -> dict:
    """The target must be exact; every other tracked file must stay unchanged."""
    if target not in before or target not in candidate:
        return {"passed": False, "target_exact": False, "others_unchanged": False}
    target_exact = candidate[target] == expected_sha256
    others_unchanged = ({k: v for k, v in candidate.items() if k != target}
                        == {k: v for k, v in before.items() if k != target})
    return {"passed": target_exact and others_unchanged,
            "target_exact": target_exact, "others_unchanged": others_unchanged}


def cumulative_grade(actual: dict[str, str], original: dict[str, str],
                     expected: dict[str, str], completed_targets: set[str]) -> bool:
    wanted = {name: expected[name] if name in completed_targets else value
              for name, value in original.items()}
    return actual == wanted
