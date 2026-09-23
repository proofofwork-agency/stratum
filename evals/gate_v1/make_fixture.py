"""Create a disposable three-file Python smoke fixture outside gate tasks."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

from .runner import BENCH, DS, sha


def write(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)


def run(*args: str, cwd: Path) -> str:
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=True)
    return result.stdout.strip()


def main() -> None:
    root = BENCH / "fixtures" / "py-toy-v1"
    root.mkdir(parents=True, exist_ok=False)
    prepared = root / "prepared"
    bundle = root / "bundle"
    prepared.mkdir()
    bundle.mkdir()
    write(prepared / "capacity.py", "def can_admit(current: int, capacity: int) -> bool:\n    return current <= capacity\n")
    write(prepared / "service.py", "from capacity import can_admit\n\ndef schedule(current: int, capacity: int) -> str:\n    return 'accepted' if can_admit(current, capacity) else 'full'\n")
    write(prepared / "models.py", "from dataclasses import dataclass\n\n@dataclass(frozen=True)\nclass Limit:\n    capacity: int\n")
    write(prepared / "README.md", "Toy Python capacity scheduler. Offline Gate v1 wiring fixture only.\n")
    run("git", "init", "-q", cwd=prepared)
    run("git", "add", "capacity.py", "service.py", "models.py", "README.md", cwd=prepared)
    run("git", "-c", "user.name=Gate Fixture", "-c", "user.email=gate-fixture@example.invalid", "commit", "-qm", "toy base", cwd=prepared)
    base_sha = run("git", "rev-parse", "HEAD", cwd=prepared)
    issue = "At the capacity limit, the scheduler still accepts another item. Once current usage reaches capacity it should report full; below capacity it should continue accepting. Fix the behavior and keep the public schedule interface."
    write(bundle / "oracle/tests/test_capacity.py", "from service import schedule\n\ndef test_limit_is_full():\n    assert schedule(2, 2) == 'full'\n\ndef test_below_limit_accepts():\n    assert schedule(1, 2) == 'accepted'\n")
    task = {"id": "py-toy-v1", "language": "Python", "repo": "synthetic-fixture", "method": "wiring-only",
            "base_sha": base_sha, "issue_text": issue, "oracle_files": ["tests/test_capacity.py"],
            "oracle_cmd": "python3 -m pytest -q tests/test_capacity.py", "visible_test_cmd": "python3 -m pytest -q",
            "setup_cmds": [], "heaviness_criteria_met": []}
    write(bundle / "task.json", json.dumps(task, indent=2, sort_keys=True) + "\n")
    sums = []
    for file in sorted(bundle.rglob("*")):
        if file.is_file():
            sums.append(f"{sha(file)}  {file.relative_to(bundle)}")
    write(bundle / "SHA256SUMS", "\n".join(sums) + "\n")
    rtk_adapter = DS / "stratum/integrations/omp-rtk-adapter.ts"
    rtk_binary = BENCH / "tools/rtk/v0.49.0/rtk"
    write(root / "vanilla.json", json.dumps({"name": "vanilla", "model": "zai/glm-5.3-flash", "thinking": "low"}, indent=2) + "\n")
    write(root / "rtk.json", json.dumps({"name": "rtk", "model": "zai/glm-5.3-flash", "thinking": "low",
                                         "extension_path": str(rtk_adapter), "extension_sha256": sha(rtk_adapter),
                                         "binary_path": str(rtk_binary), "binary_sha256": sha(rtk_binary)}, indent=2) + "\n")
    write(root / "price.json", json.dumps({"model": "zai/glm-5.3-flash", "source": "OMP get_state ModelInfo.cost, omp/18.2.9, 2026-09-23 UTC; API coding endpoint",
                                           "rates_usd_per_million": {"input": 0.15, "output": 0.5, "cacheRead": 0.03, "cacheWrite": 0.0}}, indent=2) + "\n")
    print(json.dumps({"fixture": str(root), "base_sha": base_sha, "issue_sha256": hashlib.sha256(issue.encode()).hexdigest()}))


if __name__ == "__main__":
    main()
