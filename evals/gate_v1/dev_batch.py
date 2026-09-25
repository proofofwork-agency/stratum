"""DEV batch driver: repeated, seeded-order paired runs (DEV tasks only).

Usage:
  python -m evals.gate_v1.dev_batch --manifest M --batch-id ID --repeats 2 --seed 11 \
      --task T1 --task T2 --arm A1 --arm A2 [--caps ...]

For each repeat and each task, the arm order is shuffled with a seeded RNG and the
runs are executed SEQUENTIALLY via `runner run` (no concurrency, no shared load).
Existing run dirs are skipped, so an interrupted batch resumes. Sealed tasks are refused,
except with --screen, which additionally requires the runner's sealed-bundle unlock record
(STRATUM_SCREEN_UNLOCK; see the screen protocol §8). Sequences (--sequence) run as one
session with the per-run caps multiplied by the number of issues. With --infra-retries 1 (the
screen), a run that fails on infrastructure (the runner died without a result, or the result's
failure class is `infra_error`) is retried once as `<run>-retry1`, in the same order position
(protocol §9); a cap hit or a broken patch is a normal failure and is never retried.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve()
STRATUM = HERE.parents[2]
BENCH = STRATUM.parent / ".bench"


def boot_time() -> int | None:
    """Host boot epoch seconds; macOS sysctl, with a Linux test/DEV fallback."""
    try:
        output = subprocess.check_output(["sysctl", "kern.boottime"], text=True, stderr=subprocess.DEVNULL)
        match = re.search(r"\bsec\s*=\s*(\d+)", output)
        if match:
            return int(match.group(1))
    except (OSError, subprocess.CalledProcessError):
        pass
    try:
        for line in Path("/proc/stat").read_text().splitlines():
            if line.startswith("btime "):
                return int(line.split()[1])
    except OSError:
        pass
    return None


def sample_clock(wall=None, monotonic=None, boot=None) -> dict:
    """Injected callables make sleep/restart decisions deterministic in tests."""
    wall_seconds = (wall or time.time)()
    return {"wall_utc": datetime.fromtimestamp(wall_seconds, timezone.utc).isoformat(),
            "wall_seconds": wall_seconds, "monotonic_seconds": (monotonic or time.monotonic)(),
            "boot_epoch_seconds": (boot or boot_time)()}


def interruption_reason(before: dict, after: dict, threshold: float) -> str | None:
    b0, b1 = before["boot_epoch_seconds"], after["boot_epoch_seconds"]
    if b0 is not None and b1 is not None and b0 != b1:
        return "host rebooted during run"
    drift = (after["wall_seconds"] - before["wall_seconds"]) - (after["monotonic_seconds"] - before["monotonic_seconds"])
    # A sleep shows as positive drift; a wall clock stepped back during the run shows as negative drift.
    return f"host slept or wall clock jumped: drift {drift:.1f}s, |drift| > {threshold:.1f}s" if abs(drift) > threshold else None


def record_interruption(run_dir: Path, before: dict, after: dict, reason: str, threshold: float) -> None:
    """Keep the runner's result evidence but make the attempt score as infrastructure."""
    run_dir.mkdir(parents=True, exist_ok=True)
    receipt = {"reason": reason, "threshold_seconds": threshold, "before": before, "after": after}
    (run_dir / "batch-interruption.json").write_text(json.dumps(receipt, indent=1))
    result_path = run_dir / "result.json"
    if result_path.exists():
        result = json.loads(result_path.read_text())
        result["batch_interruption"] = receipt | {"original_passed": result.get("passed"),
                                                  "original_failure_class": (result.get("grade") or {}).get("failure_class")}
        result["passed"] = False
        result.setdefault("grade", {})["failure_class"] = "infra_error"
        result["grade"]["passed"] = False
        temp = result_path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(result, indent=1))
        temp.replace(result_path)


def infra_failure(run_dir: Path) -> bool:
    """Protocol §9: the runner died without a result, or the run ended in an infrastructure error."""
    if (run_dir / "batch-interruption.json").exists():
        return True
    result = run_dir / "result.json"
    if not result.exists():
        return True
    return (json.loads(result.read_text()).get("grade") or {}).get("failure_class") == "infra_error"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--batch-id", required=True)
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--task", action="append", default=[])
    ap.add_argument("--sequence", action="append", default=[])
    ap.add_argument("--arm", action="append", required=True)
    ap.add_argument("--max-turns", default="120")
    ap.add_argument("--max-tokens", default="5000000")
    ap.add_argument("--max-cost-usd", default="0.75")
    ap.add_argument("--wall-cap-seconds", default="2400")
    ap.add_argument("--oracle-cap-seconds", default="600")
    ap.add_argument("--min-free-bytes", default="6000000000")
    ap.add_argument("--stop-after", type=int, default=0, help="stop cleanly after this many started runs (0 = all)")
    ap.add_argument("--screen", action="store_true", help="held-out screen: sealed inputs allowed behind the unlock record")
    ap.add_argument("--infra-retries", type=int, default=0, choices=(0, 1),
                    help="protocol §9: retry a run once after an infrastructure failure")
    ap.add_argument("--sleep-drift-seconds", type=float, default=120,
                    help="mark a run as an infrastructure failure (then the retry rule applies) if |wall minus monotonic drift| "
                         "exceeds this threshold")
    a = ap.parse_args()
    if a.sleep_drift_seconds <= 0:
        raise SystemExit("--sleep-drift-seconds must be positive")
    if not a.task and not a.sequence:
        raise SystemExit("Nothing to run: give --task and/or --sequence")
    for t in a.task + a.sequence:
        if "/sealed/" in str(Path(t).resolve()):
            if not a.screen:
                raise SystemExit("Refusing sealed input in a DEV batch")
            if not os.environ.get("STRATUM_SCREEN_UNLOCK"):
                raise SystemExit("Screen batch needs STRATUM_SCREEN_UNLOCK (protocol §8)")
    rng = random.Random(a.seed)
    plan = []
    for r in range(a.repeats):
        for t in a.task + a.sequence:
            arms = list(a.arm)
            rng.shuffle(arms)
            for arm in arms:
                plan.append((r, t, arm))
    plan_file = BENCH / "batches" / f"{a.batch_id}-plan.json"
    plan_file.parent.mkdir(parents=True, exist_ok=True)
    plan_json = json.dumps([{"repeat": r, "task": t, "arm": arm} for r, t, arm in plan], indent=1)
    if plan_file.exists() and plan_file.read_text() != plan_json:
        raise SystemExit(f"Existing plan differs for batch {a.batch_id}; use a new batch id")
    plan_file.write_text(plan_json)
    failures: list[str] = []
    incomplete: list[str] = []
    infra_incomplete: list[str] = []
    started = 0
    for r, t, arm in plan:
        if a.stop_after and started >= a.stop_after:
            print(f"=== stop-after {a.stop_after} reached; remaining runs not started", flush=True)
            break
        is_seq = t in a.sequence
        task_id = Path(t).name
        variant = json.loads(Path(arm).read_text()).get("variant") or json.loads(Path(arm).read_text())["name"]
        base_id = f"{a.batch_id}-{task_id}-{variant}-r{r}"
        # A sequence is one session over several issues: per-run caps scale with the issue count.
        k = len(json.loads((Path(t) / "sequence.json").read_text())["bundles"]) if is_seq else 1
        scale = lambda v, f=float: str(f(v) * k) if k > 1 else v  # noqa: E731
        for attempt in range(a.infra_retries + 1):
            run_id = base_id if attempt == 0 else f"{base_id}-retry{attempt}"
            run_dir = BENCH / "runs" / run_id
            if run_dir.exists():
                if a.infra_retries and infra_failure(run_dir):
                    print(f"infra failure on existing {run_id}", flush=True)
                    continue
                if (run_dir / "result.json").exists():
                    print(f"skip completed {run_id}", flush=True)
                else:
                    print(f"INCOMPLETE existing {run_id} (no result.json); not re-run automatically", flush=True)
                    incomplete.append(run_id)
                break
            cmd = [sys.executable, "-m", "evals.gate_v1.runner", "run", "--manifest", a.manifest,
                   "--sequence" if is_seq else "--task", str(Path(t) / "sequence.json") if is_seq else t, "--arm", arm,
                   "--run-id", run_id, "--max-turns", scale(a.max_turns, int), "--max-tokens", scale(a.max_tokens, int),
                   "--max-cost-usd", scale(a.max_cost_usd), "--wall-cap-seconds", scale(a.wall_cap_seconds),
                   "--oracle-cap-seconds", a.oracle_cap_seconds, "--min-free-bytes", a.min_free_bytes]
            started += 1
            before = sample_clock()
            print(f"=== start {run_id}", flush=True)
            proc = subprocess.run(cmd, cwd=STRATUM, capture_output=True, text=True)
            after = sample_clock()
            clock_receipt = {"before": before, "after": after, "threshold_seconds": a.sleep_drift_seconds}
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "batch-clock.json").write_text(json.dumps(clock_receipt, indent=1))
            tail = (proc.stdout.strip().splitlines() or [""])[-1]
            print(f"=== end {run_id} rc={proc.returncode} {tail}", flush=True)
            reason = interruption_reason(before, after, a.sleep_drift_seconds)
            if reason:
                record_interruption(run_dir, before, after, reason, a.sleep_drift_seconds)
                print(f"INFRASTRUCTURE INTERRUPTED {run_id}: {reason}; applying the existing infra-retry rule", flush=True)
            if proc.returncode:
                print(proc.stderr[-1500:], flush=True)
                failures.append(run_id)
            if not (a.infra_retries and infra_failure(run_dir)):
                break
            last = attempt == a.infra_retries
            print(f"=== infra failure {run_id}; {'no retry left' if last else 'retrying once in the same order position (protocol §9)'}",
                  flush=True)
        else:
            infra_incomplete.append(base_id)
    print(json.dumps({"batch": a.batch_id, "planned": len(plan), "failures": failures, "incomplete": incomplete,
                      "infra_incomplete": infra_incomplete}), flush=True)
    return 1 if failures or incomplete or infra_incomplete else 0


if __name__ == "__main__":
    raise SystemExit(main())
