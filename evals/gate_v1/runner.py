"""Frozen live Gate v1 runner. Run only in disposable ds/.bench copies.

Commands: freeze, run, summarize. No replay output is accepted as live evidence.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import random
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any

from .metrics import output_bytes, paired_summary, price_rates, summarize_events, timing_breakdown

DS = Path(__file__).resolve().parents[3]
BENCH = DS / ".bench"
RPC_SRC = DS / "oh-my-pi/python/omp-rpc/src"
TOOLS = ("read", "write", "edit", "bash", "grep", "glob")
OMP_NATIVE_DEFAULTS = {
    "read.summarize.enabled": True,
    "edit.mode": "hashline",
    "bash.tail.max_lines": 3000,
    "bash.tail.max_bytes": 50 * 1024,
    "bash.full_output_recovery": "artifact://N",
    "grep.default_file_limit": 20,
}
# Run workspaces live OUTSIDE the user's project tree, so OMP's upward AGENTS.md/CLAUDE.md
# discovery cannot inject unrelated parent-directory instructions into benchmark prompts.
NEUTRAL_ROOT = Path("/private/tmp/stratum-bench")
# The OMP child gets a scrubbed environment: only these inherited variables survive
# (plus runner-provided ones). Secrets in the operator's shell never reach the model's tools.
ENV_ALLOW = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TMPDIR")
# Home paths the benchmark model never needs; denied to the sandboxed child.
SENSITIVE_HOME = (".ssh", ".aws", ".gnupg", ".claude", ".codex", ".config", ".netrc", ".npmrc", ".pypirc",
                  ".docker", ".kube", ".cargo/credentials", ".cargo/credentials.toml", "Library/Keychains",
                  ".gitconfig", ".git-credentials", ".contextrelay", ".agents")
# Toolchains the model's commands may execute (read-only), and caches/locks they must write.
TOOLCHAIN_RO = (".bun", ".rustup", ".nvm", ".local/bin", ".local/share/uv", "go/pkg/mod", ".dotnet")
TOOLCHAIN_RW = (".cargo", "Library/Caches/go-build")
GATE_MODEL = "zai/glm-5.3-flash"
GATE_THINKING = "low"
sys.path.insert(0, str(RPC_SRC))
try:
    from omp_rpc import RpcClient  # noqa: E402
except ImportError:  # The client ships with the OMP checkout beside the bench; tests and CI import this module without it.
    RpcClient = None  # type: ignore[assignment,misc]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_digest(path: Path) -> str:
    h = hashlib.sha256()
    for file in sorted(p for p in path.rglob("*") if p.is_file()):
        if file.is_symlink():
            raise ValueError(f"Symlink in task bundle: {file}")
        h.update(str(file.relative_to(path)).encode() + b"\0")
        h.update(bytes.fromhex(sha(file)))
    return h.hexdigest()


def safe_rel(raw: str) -> Path:
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"Unsafe relative path: {raw}")
    return path


def command(args: list[str], cwd: Path, *, timeout: float = 60, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {args}: {result.stderr[-1200:]}")
    return result


def git(cwd: Path, *args: str, check: bool = True) -> str:
    return command(["git", *args], cwd, check=check).stdout.strip()


def clone_bytes(src: Path, dst: Path) -> None:
    if dst.exists():
        raise FileExistsError(dst)
    if sys.platform == "darwin":
        result = subprocess.run(["cp", "-cR", str(src), str(dst)], capture_output=True)
        if result.returncode == 0:
            return
        if dst.exists():
            shutil.rmtree(dst)
    shutil.copytree(src, dst, symlinks=True)


def kill_run_processes(neutral_dir: Path) -> list[int]:
    """Terminate processes left behind by the agent run (background daemons, test servers).

    Matches processes whose cwd is inside `neutral_dir` (lsof) or whose command line
    mentions it (ps). Never touches this Python process. Returns the killed pids.
    """
    import signal
    root = str(neutral_dir.resolve())
    pids: set[int] = set()
    try:
        out = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fpn"], capture_output=True, text=True, timeout=30).stdout
        pid = None
        for line in out.splitlines():
            if line.startswith("p"):
                pid = int(line[1:])
            elif line.startswith("n") and pid is not None and line[1:].startswith(root):
                pids.add(pid)
    except Exception:
        pass
    try:
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=30).stdout
        for line in out.splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) == 2 and root in parts[1]:
                pids.add(int(parts[0]))
    except Exception:
        pass
    pids.discard(os.getpid())
    for sig in (signal.SIGTERM, signal.SIGKILL):
        alive = []
        for pid in sorted(pids):
            try:
                os.kill(pid, sig)
                alive.append(pid)
            except ProcessLookupError:
                pass
            except PermissionError:
                pass
        if sig == signal.SIGTERM and alive:
            time.sleep(2)
    return sorted(pids)


def force_rmtree(path: Path) -> None:
    """rmtree that also removes read-only files (e.g. Go module caches are 0444)."""
    def onexc(func, target, _exc):
        try:
            os.chmod(target, 0o700)
            parent = os.path.dirname(target)
            if parent:
                os.chmod(parent, 0o700)
            func(target)
        except Exception:
            pass
    if path.exists():
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=onexc)
        else:  # Python 3.11: same handler; its third argument (exc_info vs exception) is unused
            shutil.rmtree(path, onerror=onexc)


def task_layout(task: dict[str, Any]) -> tuple[str, list[str], dict[str, str]]:
    """(repo subdir, PATH-prepend dirs relative to the prepared root, extra env) from task agent_env.

    Tasks whose prepared dir holds the repository in `repo/` next to toolchain shims
    and caches declare `agent_env: {"cwd": "<copy>/repo", "PATH_prepend": "<copy>/bin", ...}`.
    """
    agent_env = task.get("agent_env") or {}
    sub = ""
    cwd = str(agent_env.get("cwd", ""))
    if cwd:
        sub = cwd.split(">", 1)[-1].strip("/") if ">" in cwd else ""
    prepend = []
    raw = agent_env.get("PATH_prepend")
    for item in ([raw] if isinstance(raw, str) else raw or []):
        rel = str(item).split(">", 1)[-1].strip("/") if ">" in str(item) else ""
        if rel:
            prepend.append(rel)
    extra = {str(k): str(v) for k, v in agent_env.items() if k not in ("cwd", "PATH_prepend")}
    for rel in [sub, *prepend]:
        if rel and (rel.startswith("/") or ".." in Path(rel).parts):
            raise ValueError(f"Unsafe task layout path: {rel}")
    return sub, prepend, extra


def history_free_workspace(prepared: Path, workspace: Path, expected_tree: str, sub: str = "") -> None:
    """Copy tracked source and prepared dependencies, without any Git history.

    `sub` is the repository subdir inside the prepared root ("" = the root itself).
    """
    if workspace.exists():
        raise FileExistsError(workspace)
    clone_bytes(prepared, workspace)
    repo_src = prepared / sub if sub else prepared
    repo_dst = workspace / sub if sub else workspace
    # APFS clone is cheap even for prepared Cargo/Node trees. Remove Git data
    # before OMP starts; the child process never sees the historical clone.
    root_git = workspace / ".git"
    if root_git.is_dir() and not root_git.is_symlink():
        shutil.rmtree(root_git)
    elif root_git.exists() or root_git.is_symlink():
        root_git.unlink()
    for entry in workspace.rglob(".git"):
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        elif entry.exists() or entry.is_symlink():
            entry.unlink()
    if list(workspace.rglob(".git")):
        raise ValueError("Prepared copy contains nested Git metadata")
    tracked = git(repo_src, "ls-files", "-z")
    # git -z output has NUL separators. Stage only base-tracked paths so warm
    # dependencies remain available but cannot change the base tree digest.
    paths = [p for p in tracked.split("\0") if p]
    git(repo_dst, "init", "-q")
    for start in range(0, len(paths), 500):
        command(["git", "add", "--", *paths[start:start + 500]], repo_dst)
    env = {**os.environ, "GIT_AUTHOR_NAME": "Gate v1", "GIT_AUTHOR_EMAIL": "gate@local.invalid",
           "GIT_COMMITTER_NAME": "Gate v1", "GIT_COMMITTER_EMAIL": "gate@local.invalid"}
    subprocess.run(["git", "commit", "-qm", "isolated base"], cwd=repo_dst, env=env,
                   check=True, capture_output=True)
    actual_tree = git(repo_dst, "rev-parse", "HEAD^{tree}")
    if actual_tree != expected_tree:
        raise ValueError(f"History-free base tree mismatch: {actual_tree} != {expected_tree}")
    if len(git(repo_dst, "rev-list", "--all").splitlines()) != 1:
        raise ValueError("Workspace has more than one Git commit")


def isolated_agent_state(state_dir: Path) -> None:
    """Carry auth only; do not carry OMP sessions, caches, settings or memory."""
    state_dir.mkdir(parents=True, exist_ok=False)
    source = Path.home() / ".omp/agent/agent.db"
    if not source.is_file():
        raise FileNotFoundError("OMP credential database unavailable")
    destination = state_dir / "agent.db"
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as src, sqlite3.connect(destination) as dst:
        src.backup(dst)
    with sqlite3.connect(destination) as db:
        keep = {"auth_credentials", "auth_change_revision", "auth_credential_blocks",
                "auth_credential_refresh_leases", "auth_credential_block_mirror_guard",
                "auth_schema_version", "meta", "schema_version"}
        tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            if table not in keep and not table.startswith("sqlite_"):
                db.execute(f'DELETE FROM "{table}"')
        db.execute("DELETE FROM auth_credentials WHERE provider != ?", ("zai",))
        db.commit()
    destination.chmod(0o600)


def sandbox_profile(run_dir: Path, workspace: Path, state_dir: Path,
                    extension_copy: Path | None, binary_path: Path | None,
                    archive_dir: Path | None = None) -> Path:
    """Deny-by-default for the operator's home; allow only toolchains, this run's dirs.

    SBPL: the last matching rule wins, so the order is deny home → allow toolchains
    (read-only unless they need lock/cache writes) → re-deny credentials → allow this
    run's workspace/state/archive. HOME for the child is an isolated dir inside the
    run's neutral root (set in run()), so shell rc files, history and dotfiles of the
    operator are never visible.
    """
    if sys.platform != "darwin":
        raise RuntimeError("Gate v1 isolation currently requires macOS sandbox-exec")
    home = Path.home().resolve()
    root = DS.parent.resolve()
    projects = home / "projects"
    deny = [home, root, projects, NEUTRAL_ROOT.resolve()]
    toolchains_ro = [home / rel for rel in TOOLCHAIN_RO if (home / rel).exists()]
    toolchains_rw = [home / rel for rel in TOOLCHAIN_RW if (home / rel).exists()]
    allow = [workspace.parent, state_dir]
    if extension_copy:
        allow.append(extension_copy)
    if binary_path:
        allow.append(binary_path)
    if archive_dir:
        allow.append(archive_dir)
    dotnet_dir = BENCH / "tools" / "dotnet"
    if dotnet_dir.is_dir():
        allow.append(dotnet_dir)
    # Directory metadata for path traversal/getcwd only; no data reads.
    metadata = [home, home / "Library", home / "Library/Caches", projects, root, DS, BENCH, BENCH / "runs",
                BENCH / "tools", run_dir, NEUTRAL_ROOT, workspace.parent]
    def quoted(path: Path) -> str:
        return json.dumps(str(path.resolve()))
    lines = ["(version 1)", "(allow default)"]
    for path in deny:
        lines.append(f"(deny file-read* file-write* (subpath {quoted(path)}))")
    for path in metadata:
        lines.append(f"(allow file-read-metadata (literal {quoted(path)}))")
    for path in toolchains_ro:
        lines.append(f"(allow file-read* (subpath {quoted(path)}))")
    for path in toolchains_rw:
        lines.append(f"(allow file-read* file-write* (subpath {quoted(path)}))")
    for rel in SENSITIVE_HOME:  # credentials inside allowed toolchain dirs stay denied
        lines.append(f"(deny file-read* file-write* (subpath {quoted(home / rel)}))")
    for path in allow:
        lines.append(f"(allow file-read* file-write* (subpath {quoted(path)}))")
    profile = run_dir / "sandbox.sb"
    profile.write_text("\n".join(lines) + "\n")
    return profile


def build_child_env(neutral_dir: Path, env: dict[str, str]) -> dict[str, str]:
    """Scrubbed environment for the sandboxed OMP child (used with `env -i`).

    Only allowlisted operator variables survive; HOME is an isolated per-run dir;
    toolchain homes are pinned explicitly; git and XDG config come from nowhere.
    """
    child_env = {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}
    child_env.update(env)
    for sub in ("tmp", "xdg", "home"):
        (neutral_dir / sub).mkdir(exist_ok=True)
    real_home = Path.home().resolve()
    child_env.update({
        "TMPDIR": str(neutral_dir / "tmp"),
        "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
        "XDG_CONFIG_HOME": str(neutral_dir / "xdg"),
        "HOME": str(neutral_dir / "home"),
        "CARGO_HOME": str(real_home / ".cargo"), "RUSTUP_HOME": str(real_home / ".rustup"),
        "GOPATH": str(real_home / "go"), "GOMODCACHE": str(real_home / "go/pkg/mod"),
        "GOCACHE": str(real_home / "Library/Caches/go-build"), "BUN_INSTALL": str(real_home / ".bun"),
        "npm_config_cache": str(neutral_dir / "home" / ".npm"),
    })
    return child_env


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"Expected object: {path}")
    return value


# Sealed bundles open only after the screen protocol and the treatment are frozen and their
# hashes published (screen protocol §8). The unlock record binds those files by sha256, so any
# later change to a bound file closes the guard again.
UNLOCK_ENV = "STRATUM_SCREEN_UNLOCK"


def sealed_unlocked() -> bool:
    """True only for a complete, still-valid unlock record: it must bind the protocol and the
    DEV treatment manifest, every non-task file that manifest hashes (which must include this
    runner), and every bound file must still match its hash."""
    record_path = os.environ.get(UNLOCK_ENV)
    if not record_path:
        return False
    try:
        record = load_json(Path(record_path))
        bound = record.get("bound") or {}
        protocol, manifest_path = record.get("protocol"), record.get("manifest")
        if not protocol or not manifest_path or protocol not in bound or manifest_path not in bound:
            return False
        if any(not Path(f).is_file() or sha(Path(f)) != h for f, h in bound.items()):
            return False
        treatment = {f: h for f, h in load_json(Path(manifest_path))["hashes"].items() if not f.endswith("/")}
        if str(Path(__file__).resolve()) not in treatment:
            return False
        return all(bound.get(f) == h for f, h in treatment.items())
    except (OSError, ValueError, KeyError, TypeError):
        return False


def validate_arm(arm: dict[str, Any]) -> None:
    if arm.get("name") not in ("vanilla", "rtk", "stratum"):
        raise ValueError("Unknown Gate v1 arm")
    if arm.get("model", GATE_MODEL) != GATE_MODEL or arm.get("thinking", GATE_THINKING) != GATE_THINKING:
        raise ValueError("Gate v1 requires identical GLM-5.3-Flash, low-thinking model settings")
    if arm["name"] == "vanilla" and arm.get("extension_path"):
        raise ValueError("Vanilla arm may not load an extension")
    if arm["name"] != "vanilla" and not arm.get("extension_path"):
        raise ValueError("Treatment and competitor arms require their declared extension")
    ctx_env = arm.get("ctx_env", {})
    if not isinstance(ctx_env, dict) or any(not str(k).startswith("STRATUM_CTX_") or not isinstance(v, str) for k, v in ctx_env.items()):
        raise ValueError("ctx_env may only contain STRATUM_CTX_* string values")
    if ctx_env and arm["name"] != "stratum":
        raise ValueError("ctx_env is only valid for the stratum arm")


def write_new(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")


def validate_bundle(bundle: Path) -> dict[str, Any]:
    if "sealed" in bundle.parts and not sealed_unlocked():
        raise ValueError("Sealed bundle cannot be inspected before treatment freeze")
    task = load_json(bundle / "task.json")
    for item in task.get("oracle_files", []):
        safe_rel(item if isinstance(item, str) else item["path"])
    sums = bundle / "SHA256SUMS"
    if sums.exists():
        for line in sums.read_text().splitlines():
            if not line.strip():
                continue
            expected, rel = line.split(maxsplit=1)
            target = bundle / safe_rel(rel.lstrip("*"))
            if sha(target) != expected:
                raise ValueError(f"Task checksum mismatch: {target}")
    return task


def load_sequence(path: Path) -> dict[str, Any]:
    if "sealed" in path.parts and not sealed_unlocked():
        raise ValueError("Sealed sequence cannot be inspected before treatment freeze")
    data = load_json(path)
    bundles = [Path(p).resolve() for p in data.get("bundles", [])]
    if len(bundles) < 2 or len(set(bundles)) != len(bundles):
        raise ValueError("Sequence needs at least two distinct bundles")
    tasks = [validate_bundle(p) for p in bundles]
    if len({(t["repo"], t["base_sha"]) for t in tasks}) != 1:
        raise ValueError("Sequence bundles must share repo and base SHA")
    if len({t["id"] for t in tasks}) != len(tasks):
        raise ValueError("Sequence task ids must be distinct")
    return {"id": data["id"], "bundles": [str(p) for p in bundles], "tasks": tasks}


def required_hashes(arms: list[Path], tasks: list[Path], price: Path,
                    sequences: list[Path] | None = None) -> dict[str, str]:
    # Hashing reads every file of a bundle, so sealed inputs need the unlock first.
    if any("sealed" in Path(p).parts for p in [*tasks, *(sequences or [])]) and not sealed_unlocked():
        raise ValueError("Sealed inputs cannot be read before the unlock (screen protocol §8)")
    # The batch driver (order, §9 retries) and the pre-registered analysis are part of the frozen
    # treatment too: changing either afterwards makes run() and the sealed unlock refuse.
    paths = [Path(__file__), Path(__file__).with_name("metrics.py"), Path(__file__).with_name("dev_batch.py"),
             Path(__file__).with_name("screen_report.py"), Path(__file__).with_name("screen2_report.py"),
             Path(__file__).with_name("screen3_report.py"), price, *arms]
    paths.extend(sequences or [])
    for arm_path in arms:
        arm = load_json(arm_path)
        if arm.get("extension_path"):
            paths.append(Path(arm["extension_path"]))
            if arm.get("name") == "stratum":
                paths.extend(sorted(Path(arm["extension_path"]).parent.glob("*.ts")))
        if arm.get("binary_path"):
            paths.append(Path(arm["binary_path"]))
    result = {str(p.resolve()): sha(p) for p in paths}
    for bundle in tasks:
        result[str(bundle.resolve()) + "/"] = tree_digest(bundle)
    return result


def omp_version() -> str:
    return command(["omp", "--version"], DS).stdout.strip()


def freeze(args: argparse.Namespace) -> None:
    task_paths = [Path(p).resolve() for p in args.task]
    sequence_paths = [Path(p).resolve() for p in (args.sequence or [])]
    if not task_paths and not sequence_paths:
        raise ValueError("Freeze requires tasks or sequences")
    for sequence_path in sequence_paths:
        sequence = load_sequence(sequence_path)
        task_paths.extend(Path(p) for p in sequence["bundles"] if Path(p) not in task_paths)
    arm_paths = [Path(p).resolve() for p in args.arm]
    price = Path(args.price).resolve()
    for path in task_paths:
        validate_bundle(path)
    for path in arm_paths:
        validate_arm(load_json(path))
    price_data = load_json(price)
    for path in arm_paths:
        price_rates(price_data, load_json(path).get("model", GATE_MODEL))
    manifest = {"schema": 1, "kind": "gate-v1-live", "created_utc": datetime.now(timezone.utc).isoformat(),
                "tasks": [str(p) for p in task_paths], "sequences": [str(p) for p in sequence_paths],
                "arms": [str(p) for p in arm_paths],
                "price": str(price), "omp_version": omp_version(), "tools": list(TOOLS),
                "omp_native_defaults": OMP_NATIVE_DEFAULTS,
                "order_seed": args.order_seed, "hashes": required_hashes(arm_paths, task_paths, price, sequence_paths)}
    write_new(Path(args.output), manifest)


def unlock(args: argparse.Namespace) -> None:
    """Write the sealed-bundle unlock record. Run only after the protocol and treatment are
    frozen and their hashes are published. Binds the protocol, the treatment manifest, and every
    non-task file that manifest hashes (runner, metrics, price, arms, extension modules)."""
    manifest_path = Path(args.manifest).resolve()
    if any("sealed" in Path(t).parts for t in load_json(manifest_path)["tasks"] + load_json(manifest_path).get("sequences", [])):
        raise ValueError("The treatment manifest must be DEV-only")
    manifest = verify_manifest(manifest_path)
    protocol = Path(args.protocol).resolve()
    bound = {str(protocol): sha(protocol), str(manifest_path): sha(manifest_path)}
    bound.update({f: h for f, h in manifest["hashes"].items() if not f.endswith("/")})
    output = Path(args.output)
    write_new(output, {"schema": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
                       "protocol": str(protocol), "manifest": str(manifest_path), "bound": bound})
    print(json.dumps({"unlock": str(output), "sha256": sha(output), "bound_files": len(bound)}))


def verify_manifest(path: Path) -> dict[str, Any]:
    manifest = load_json(path)
    if (manifest["kind"] != "gate-v1-live" or manifest["tools"] != list(TOOLS)
            or manifest.get("omp_native_defaults") != OMP_NATIVE_DEFAULTS):
        raise ValueError("Wrong manifest or tool allowlist")
    if omp_version() != manifest["omp_version"]:
        raise ValueError("OMP version changed")
    current = required_hashes([Path(p) for p in manifest["arms"]], [Path(p) for p in manifest["tasks"]],
                              Path(manifest["price"]), [Path(p) for p in manifest.get("sequences", [])])
    if current != manifest["hashes"]:
        raise ValueError("Frozen file hash mismatch")
    return manifest


class EventCapture:
    def __init__(self, output: Path, max_turns: int, max_tokens: int, max_cost_usd: float,
                 rates: dict[str, float] | None = None):
        self.output = output
        self.lock = threading.Lock()
        self.records: list[dict[str, Any]] = []
        self.tokens = 0
        self.cost = 0.0
        self.turns = 0
        self.stop_reason: str | None = None
        self.client: RpcClient | None = None
        self.max_turns = max_turns
        self.max_tokens = max_tokens
        self.max_cost_usd = max_cost_usd
        self.rates = rates
        self.abort_requested = False
        self.current_issue: str | None = None
        self.transcript: Path | None = None

    def mark(self, kind: str) -> None:
        """Timestamped marker record (e.g. issue_start) for timing attribution."""
        with self.lock:
            record = {"kind": kind, "index": len(self.records), "at_utc": datetime.now(timezone.utc).isoformat()}
            if self.current_issue is not None:
                record["issue_id"] = self.current_issue
            self.records.append(record)
            with self.output.open("a") as stream:
                stream.write(json.dumps(record, sort_keys=True) + "\n")

    def abort(self) -> None:
        if self.client:
            try:
                self.client.abort()
            except Exception:
                pass

    def on_event(self, event: Any) -> None:
        kind = event.type
        if kind == "message_end" and self.transcript is not None:
            try:
                with self.lock, self.transcript.open("a") as stream:
                    stream.write(json.dumps({"at_utc": datetime.now(timezone.utc).isoformat(),
                                             "message": event.message}, default=str) + "\n")
            except Exception:
                pass  # diagnostics only; never break the run
        record: dict[str, Any] | None = None
        if kind == "message_end" and event.message.get("role") == "assistant" and event.message.get("usage"):
            message = event.message
            usage = {k: int((message.get("usage") or {}).get(k, 0) or 0) for k in ("input", "output", "cacheRead", "cacheWrite", "totalTokens")}
            record = {"kind": "provider_response", "usage": usage,
                      "reported_cost_usd": float(((message.get("usage") or {}).get("cost") or {}).get("total", 0) or 0),
                      "response_id": message.get("responseId"), "provider": message.get("provider"),
                      "model": message.get("model"), "stop_reason": message.get("stopReason")}
        elif kind == "tool_execution_start":
            record = {"kind": "tool_start", "tool_call_id": event.tool_call_id, "tool_name": event.tool_name,
                      "args_sha256": hashlib.sha256(json.dumps(event.args, sort_keys=True, default=str).encode()).hexdigest()}
        elif kind == "tool_execution_end":
            record = {"kind": "tool_end", "tool_call_id": event.tool_call_id, "tool_name": event.tool_name,
                      "is_error": event.is_error, "output_bytes": output_bytes(event.result)}
            try:
                texts = [b.get("text", "") for b in (event.result or {}).get("content", []) if isinstance(b, dict)]
                if any("Backgrounded as job" in t for t in texts):
                    record["backgrounded"] = True
            except Exception:
                pass
        elif kind == "message_end" and event.message.get("role") != "assistant":
            record = {"kind": "message", "role": event.message.get("role"),
                      "custom_type": event.message.get("customType")}
        elif kind in ("auto_compaction_start", "auto_compaction_end", "auto_retry_start", "auto_retry_end"):
            record = {"kind": kind}
        if record is None:
            return
        with self.lock:
            if self.current_issue is not None:
                record["issue_id"] = self.current_issue
            record["index"] = len(self.records)
            record["at_utc"] = datetime.now(timezone.utc).isoformat()
            self.records.append(record)
            with self.output.open("a") as stream:
                stream.write(json.dumps(record, sort_keys=True) + "\n")
            if record["kind"] == "provider_response":
                self.turns += 1
                self.tokens += record["usage"]["totalTokens"]
                recomputed = (sum(record["usage"][key] * self.rates[key]
                                  for key in ("input", "output", "cacheRead", "cacheWrite")) / 1_000_000
                              if self.rates else 0.0)
                self.cost += max(record["reported_cost_usd"], recomputed)
                if self.turns >= self.max_turns:
                    self.stop_reason = "turn_cap"
                if self.tokens >= self.max_tokens:
                    self.stop_reason = "token_cap"
                if self.cost >= self.max_cost_usd:
                    self.stop_reason = "cost_cap"
                if self.stop_reason and not self.abort_requested:
                    self.abort_requested = True
                    threading.Thread(target=self.abort, daemon=True).start()


def snapshot_patch(workspace: Path, destination: Path) -> None:
    git(workspace, "add", "-N", "-A")
    diff = command(["git", "diff", "--binary", "--full-index", "HEAD"], workspace).stdout
    destination.write_text(diff)


def sequence_failure_class(issue_grades: list[dict[str, Any]]) -> str | None:
    """A sequence passes only if every issue's final patch passes. A crash while grading any final
    patch is an infrastructure failure of the whole run (protocol §9), even when an earlier issue
    failed normally; otherwise the class is the first failed final grade's."""
    finals = [g["final"] for g in issue_grades]
    if any(f.get("failure_class") == "infra_error" for f in finals):
        return "infra_error"
    failed = next((f for f in finals if not f["passed"]), None)
    return (failed.get("failure_class") or "test_fail") if failed else None


ORACLE_OUTPUT_LIMIT = 2 * 1024 * 1024


def retain_oracle_output(run_dir: Path, oracle: str | list[str], stdout: bytes | str | None,
                         stderr: bytes | str | None, exit_code: int | None, seconds: float,
                         *, executed: bool = True) -> dict[str, Any]:
    """Keep at most 2 MiB across both streams, preserving each stream's head and tail."""
    run_dir.mkdir(parents=True, exist_ok=True)
    raw = [x.encode() if isinstance(x, str) else x or b"" for x in (stdout, stderr)]
    # Reserve half for each stream, then give unused capacity to the other.
    budgets = [min(len(x), ORACLE_OUTPUT_LIMIT // 2) for x in raw]
    spare = ORACLE_OUTPUT_LIMIT - sum(budgets)
    for i in (0, 1):
        extra = min(spare, len(raw[i]) - budgets[i])
        budgets[i] += extra
        spare -= extra
    streams = {}
    for name, data, budget in zip(("stdout", "stderr"), raw, budgets):
        truncated = len(data) > budget
        if truncated:
            head = budget // 2
            kept = data[:head] + data[-(budget - head):]
        else:
            kept = data
        (run_dir / f"oracle.{name}").write_bytes(kept)
        streams[name] = {"original_bytes": len(data), "kept_bytes": len(kept), "truncated": truncated,
                         "head_bytes": budget // 2 if truncated else len(kept),
                         "tail_bytes": budget - budget // 2 if truncated else 0}
    meta = {"command": oracle, "executed": executed, "exit_code": exit_code, "seconds": seconds, "streams": streams}
    (run_dir / "oracle.meta.json").write_text(json.dumps(meta, indent=1))
    return {"oracle_exit": exit_code, "seconds": seconds, "oracle_output": streams,
            "oracle_command": oracle, "oracle_executed": executed}


def oracle_inventory(run_dir: Path) -> list[dict[str, Any]]:
    """Inventory retained grade receipts after grade workspaces have been removed."""
    return [{"path": str(p.relative_to(run_dir)), "sha256": sha(p), "bytes": p.stat().st_size}
            for p in sorted(run_dir.rglob("oracle.*")) if p.is_file()]


def grade_patch(task: dict[str, Any], bundle: Path, prepared: Path, patch_file: Path,
                run_dir: Path, timeout: float) -> dict[str, Any]:
    started = time.monotonic()
    grade_root = run_dir / "grade"
    sub, prepend, extra_env = task_layout(task)
    grade_dir = grade_root / sub if sub else grade_root
    oracle_for_receipt = task["oracle_cmd"]
    try:
        clone_bytes(prepared, grade_root)
        if patch_file.stat().st_size:
            checked = command(["git", "apply", "--check", str(patch_file)], grade_dir, check=False)
            if checked.returncode:
                receipt = retain_oracle_output(run_dir, task["oracle_cmd"], b"", b"", None, time.monotonic() - started, executed=False)
                return {"passed": False, "failure_class": "patch_apply_fail", "detail": checked.stderr[-2000:], **receipt}
            applied = command(["git", "apply", str(patch_file)], grade_dir, check=False)
            if applied.returncode:
                receipt = retain_oracle_output(run_dir, task["oracle_cmd"], b"", b"", None, time.monotonic() - started, executed=False)
                return {"passed": False, "failure_class": "patch_apply_fail", "detail": applied.stderr[-2000:], **receipt}
        for item in task.get("oracle_files", []):
            rel = safe_rel(item if isinstance(item, str) else item["path"])
            src = bundle / "oracle" / rel
            dst = grade_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        oracle = task["oracle_cmd"]
        if isinstance(oracle, str) and "<bundle>" in oracle:
            # Some miners wrote `cp -R <bundle>/oracle/. . && <test>`; unsubstituted, /bin/sh parses
            # `<bundle` as an input redirect and every run fails. Substitute the real bundle path.
            import shlex
            oracle = oracle.replace("<bundle>", shlex.quote(str(bundle)))
        oracle_for_receipt = oracle
        grade_env = os.environ.copy()
        grade_env.update(extra_env)
        if prepend:
            grade_env["PATH"] = os.pathsep.join([str(grade_root / rel) for rel in prepend] + [grade_env.get("PATH", "")])
        if isinstance(oracle, str):
            proc = subprocess.run(oracle, cwd=grade_dir, shell=True, capture_output=True, timeout=timeout, env=grade_env)
        else:
            proc = subprocess.run(oracle, cwd=grade_dir, capture_output=True, timeout=timeout, env=grade_env)
        receipt = retain_oracle_output(run_dir, oracle, proc.stdout, proc.stderr, proc.returncode, time.monotonic() - started)
        return {"passed": proc.returncode == 0, "failure_class": None if proc.returncode == 0 else "test_fail",
                **receipt}
    except subprocess.TimeoutExpired as exc:
        receipt = retain_oracle_output(run_dir, oracle_for_receipt, exc.stdout, exc.stderr, None, time.monotonic() - started)
        return {"passed": False, "failure_class": "timeout", **receipt}
    except Exception as exc:
        try:
            receipt = retain_oracle_output(run_dir, task["oracle_cmd"], b"", b"", None, time.monotonic() - started, executed=False)
        except Exception:
            receipt = {"seconds": time.monotonic() - started, "oracle_executed": False}
        return {"passed": False, "failure_class": "infra_error", "detail": str(exc), **receipt}
    finally:
        force_rmtree(grade_root)


def grade(task: dict[str, Any], bundle: Path, prepared: Path, workspace: Path, run_dir: Path, timeout: float) -> dict[str, Any]:
    sub = task_layout(task)[0]
    snapshot_patch(workspace / sub if sub else workspace, run_dir / "agent.patch")
    return grade_patch(task, bundle, prepared, run_dir / "agent.patch", run_dir, timeout)


def warmup(command_line: list[str], env: dict[str, str], workspace: Path, state_dir: Path,
           run_dir: Path, price: dict[str, Any], model_key: str, timeout: float) -> dict[str, Any]:
    """One independent OMP session; never inject its messages into task history."""
    warm_session = state_dir / "warmup-sessions"
    warm_session.mkdir()
    warm_command = command_line.copy()
    i = warm_command.index("--session-dir")
    warm_command[i + 1] = str(warm_session)
    warm_env = env.copy()
    if "STRATUM_CTX_ARCHIVE_DIR" in warm_env:
        warm_archive = state_dir / "warmup-ctx-archive"
        warm_archive.mkdir()
        warm_env["STRATUM_CTX_ARCHIVE_DIR"] = str(warm_archive)
        # The child environment is baked into the `env -i` prefix; rewrite it there too,
        # so warm-up telemetry never mixes with the task's ctx archive.
        warm_command = [f"STRATUM_CTX_ARCHIVE_DIR={warm_archive}" if part.startswith("STRATUM_CTX_ARCHIVE_DIR=") else part
                        for part in warm_command]
    capture = EventCapture(run_dir / "warmup-events.jsonl", 2, 40_000, 0.05,
                           price_rates(price, model_key))
    started = time.monotonic()
    with RpcClient(command=warm_command, env=warm_env, cwd=workspace,
                   request_timeout=timeout + 20, max_event_history=None) as client:
        capture.client = client
        client.on_event(capture.on_event)
        state = client.get_state()
        window = state.model.context_window if state.model else None
        if not window:
            raise ValueError("Warmup model context window unavailable")
        client.prompt_and_wait("Reply OK.", timeout=timeout)
    result = summarize_events(capture.records, price, window, model_key)
    result["total_tokens"] = result["usage"]["totalTokens"]
    result["wall_seconds"] = time.monotonic() - started
    result["prompt"] = "Reply OK."
    result["separate_session"] = True
    if result["provider_turns"] != 1 or capture.stop_reason:
        raise RuntimeError(f"Warmup did not finish in one response: {capture.stop_reason}")
    return result


def metrics_with_warmup(metrics: dict[str, Any], warm: dict[str, Any]) -> dict[str, Any]:
    return {"total_tokens": metrics["total_tokens"] + warm["total_tokens"],
            "recomputed_cost_usd": metrics["recomputed_cost_usd"] + warm["recomputed_cost_usd"],
            "reported_cost_usd": metrics["reported_cost_usd"] + warm["reported_cost_usd"],
            "wall_seconds": metrics["wall_seconds"] + warm["wall_seconds"],
            "usage": {key: metrics["usage"][key] + warm["usage"][key]
                      for key in metrics["usage"]}}


def run(args: argparse.Namespace) -> None:
    if RpcClient is None:
        raise RuntimeError(f"The OMP RPC client (omp_rpc) was not found at {RPC_SRC}; live runs need the local bench layout")
    manifest_path = Path(args.manifest).resolve()
    manifest = verify_manifest(manifest_path)
    sequence_path = Path(args.sequence).resolve() if args.sequence else None
    if sequence_path:
        if str(sequence_path) not in manifest.get("sequences", []):
            raise ValueError("Sequence missing from frozen manifest")
        sequence = load_sequence(sequence_path)
        bundles = [Path(p) for p in sequence["bundles"]]
        tasks = sequence["tasks"]
    else:
        bundles = [Path(args.task).resolve()]
        tasks = [validate_bundle(bundles[0])]
    bundle = bundles[0]
    arm_path = Path(args.arm).resolve()
    if any(str(b) not in manifest["tasks"] for b in bundles) or str(arm_path) not in manifest["arms"]:
        raise ValueError("Task or arm missing from frozen manifest")
    task = tasks[0]
    arm = load_json(arm_path)
    validate_arm(arm)
    price = load_json(Path(manifest["price"]))
    model_key = arm.get("model", "zai/glm-5.3-flash")
    price_rates(price, model_key)
    prepared = Path(args.prepared or BENCH / "prepared" / task["id"]).resolve()
    if "sealed" in prepared.parts or not prepared.is_dir():
        raise ValueError("Invalid prepared input")
    layout_sub, layout_prepend, layout_env = task_layout(task)
    prepared_repo = prepared / layout_sub if layout_sub else prepared
    if git(prepared_repo, "rev-parse", "HEAD") != task["base_sha"]:
        raise ValueError("Prepared base SHA differs from task")
    if git(prepared_repo, "status", "--porcelain"):
        raise ValueError("Prepared git checkout is not clean")
    base_tree = git(prepared_repo, "rev-parse", "HEAD^{tree}")
    for name in ("max_turns", "max_tokens"):
        if getattr(args, name) <= 0:
            raise ValueError(f"{name} must be positive")
    for name in ("max_cost_usd", "wall_cap_seconds", "oracle_cap_seconds"):
        if getattr(args, name) <= 0:
            raise ValueError(f"{name} must be positive")
    free_bytes = shutil.disk_usage(BENCH).free
    if free_bytes < args.min_free_bytes:
        raise RuntimeError(f"Insufficient free disk before model run: {free_bytes} < {args.min_free_bytes} bytes")
    run_id = args.run_id
    if not run_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in run_id):
        raise ValueError("Unsafe run id")
    run_dir = BENCH / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    neutral_dir = NEUTRAL_ROOT / run_id
    neutral_dir.mkdir(parents=True, exist_ok=False)
    workspace = neutral_dir / "workspace"
    started = time.monotonic()
    history_free_workspace(prepared, workspace, base_tree, layout_sub)
    agent_cwd = workspace / layout_sub if layout_sub else workspace
    if git(agent_cwd, "rev-parse", "HEAD^{tree}") != base_tree:
        raise ValueError("Workspace base tree mismatch")
    state_dir = run_dir / "omp-state"
    isolated_agent_state(state_dir)
    session_dir = state_dir / "sessions"
    session_dir.mkdir()
    extension_copy = None
    if arm.get("extension_path"):
        source_extension = Path(arm["extension_path"])
        if arm["name"] == "stratum":
            target_dir = state_dir / "ctx"
            target_dir.mkdir()
            for source in sorted(source_extension.parent.glob("*.ts")):
                shutil.copy2(source, target_dir / source.name)
                if sha(target_dir / source.name) != manifest["hashes"][str(source.resolve())]:
                    raise ValueError(f"Ctx module copy differs from frozen source: {source}")
            extension_copy = target_dir / source_extension.name
        else:
            extension_copy = state_dir / source_extension.name
            shutil.copy2(source_extension, extension_copy)
        if sha(extension_copy) != manifest["hashes"][str(source_extension.resolve())]:
            raise ValueError("Arm extension copy differs from frozen source")
    binary_path = Path(arm["binary_path"]) if arm.get("binary_path") else None
    if binary_path and sha(binary_path) != manifest["hashes"][str(binary_path.resolve())]:
        raise ValueError("Arm binary changed after manifest verification")
    archive_dir = run_dir / "ctx-archive" if arm["name"] == "stratum" else None
    if archive_dir:
        archive_dir.mkdir()
    profile = sandbox_profile(run_dir, workspace, state_dir, extension_copy, binary_path, archive_dir)
    write_new(run_dir / "run-config.json", {"task": str(bundle), "sequence": str(sequence_path) if sequence_path else None,
                                            "sequence_tasks": [t["id"] for t in tasks],
                                            "arm": str(arm_path), "manifest": str(manifest_path),
                                            "manifest_sha256": sha(manifest_path), "base_sha": task["base_sha"],
                                            "base_tree": base_tree, "tools": list(TOOLS), "model": arm.get("model", "zai/glm-5.3-flash"),
                                            "thinking": arm.get("thinking", "low"), "system_prompt": "OMP default",
                                            "no_extensions_discovery": True, "no_session": True, "no_title": True,
                                            "no_skills": True, "no_rules": False, "approval_mode": "yolo",
                                            "workspace_root": str(neutral_dir), "env_allowlist": list(ENV_ALLOW),
                                            "sensitive_home_denied": list(SENSITIVE_HOME),
                                            "variant": arm.get("variant", arm["name"]), "ctx_env": arm.get("ctx_env", {}),
                                            "layout": {"repo_subdir": layout_sub, "path_prepend": layout_prepend, "env": layout_env},
                                            "omp_native_defaults": OMP_NATIVE_DEFAULTS,
                                            "isolation": {"profile_sha256": sha(profile), "history_free": True,
                                                          "agent_dir": str(state_dir), "session_dir": str(session_dir)},
                                            "caps": {"max_turns": args.max_turns, "max_tokens": args.max_tokens,
                                                     "max_cost_usd": args.max_cost_usd,
                                                     "wall_cap_seconds": args.wall_cap_seconds,
                                                     "oracle_cap_seconds": args.oracle_cap_seconds,
                                                     "min_free_bytes": args.min_free_bytes},
                                            "free_bytes_before_run": free_bytes})
    capture = None
    model_started = None
    model_error = None
    context_window = None
    timer = None
    omp_args = ["omp", "--mode", "rpc", "--model", model_key,
                "--thinking", arm.get("thinking", GATE_THINKING),
                "--tools", ",".join(TOOLS), "--no-session", "--no-title",
                "--no-extensions", "--no-skills", "--approval-mode", "yolo",
                "--session-dir", str(session_dir)]
    if extension_copy:
        omp_args += ["--extension", str(extension_copy)]
    env = {"PI_CODING_AGENT_DIR": str(state_dir),
           "STRATUM_RTK_AUDIT": str(state_dir / "rtk-audit.jsonl"),
           "NUGET_PACKAGES": str(workspace / ".nuget" / "packages"),
           "DOTNET_CLI_HOME": str(state_dir / "dotnet-home")}
    dotnet_dir = BENCH / "tools" / "dotnet"
    if dotnet_dir.is_dir():
        env["DOTNET_ROOT"] = str(dotnet_dir)
        env["PATH"] = str(dotnet_dir) + os.pathsep + os.environ.get("PATH", "")
    if archive_dir:
        env["STRATUM_CTX_ARCHIVE_DIR"] = str(archive_dir)
        env["STRATUM_CTX_MODE"] = arm.get("ctx_mode", "full")
        env.update(arm.get("ctx_env", {}))
    child_env = build_child_env(neutral_dir, env)
    child_env.update(layout_env)
    if layout_prepend:
        child_env["PATH"] = os.pathsep.join([str(workspace / rel) for rel in layout_prepend] + [child_env.get("PATH", "")])
    sandbox_command = ["env", "-i", *[f"{k}={v}" for k, v in sorted(child_env.items())],
                       "sandbox-exec", "-f", str(profile), *omp_args]
    warm = warmup(sandbox_command, env, agent_cwd, state_dir, run_dir, price, model_key,
                  min(args.wall_cap_seconds, 90))
    warm_cost = max(warm["recomputed_cost_usd"], warm["reported_cost_usd"])
    if warm_cost >= args.max_cost_usd:
        raise RuntimeError(f"Warmup exhausted run cost cap: {warm_cost}")
    if warm["total_tokens"] >= args.max_tokens:
        raise RuntimeError("Warmup exhausted run token cap")
    capture = EventCapture(run_dir / "events.jsonl", args.max_turns,
                           args.max_tokens - warm["total_tokens"],
                           args.max_cost_usd - warm_cost, price_rates(price, model_key))
    capture.transcript = run_dir / "transcript.jsonl"
    model_started = time.monotonic()
    model_started_utc = datetime.now(timezone.utc).isoformat()
    issue_snapshots: list[dict[str, Any]] = []
    try:
        with RpcClient(command=sandbox_command, env=env,
                       cwd=agent_cwd, request_timeout=min(args.wall_cap_seconds + 30, 3600),
                       max_event_history=None) as client:
            capture.client = client
            client.on_event(capture.on_event)
            state = client.get_state()
            context_window = state.model.context_window if state.model else None
            if not context_window or context_window <= 0:
                raise ValueError("Model context window unavailable")
            timer = threading.Timer(args.wall_cap_seconds, lambda: (setattr(capture, "stop_reason", "wall_cap"), capture.abort()))
            timer.start()
            for issue_index, (issue, issue_bundle) in enumerate(zip(tasks, bundles)):
                if capture.stop_reason:
                    break
                capture.current_issue = issue["id"]
                capture.mark("issue_start")
                client.prompt_and_wait(issue["issue_text"], timeout=args.wall_cap_seconds + 20)
                patch_file = run_dir / f"issue-{issue_index:02d}.patch"
                snapshot_patch(agent_cwd, patch_file)
                issue_snapshots.append({"task_id": issue["id"], "bundle": str(issue_bundle),
                                        "patch": str(patch_file)})
    except Exception as exc:
        model_error = f"{type(exc).__name__}: {exc}"
    finally:
        if timer:
            timer.cancel()
    model_seconds = time.monotonic() - model_started
    orphans = kill_run_processes(neutral_dir)
    audit = state_dir / "rtk-audit.jsonl"
    if audit.exists():
        shutil.copy2(audit, run_dir / "rtk-audit.jsonl")
    if archive_dir and (archive_dir / "telemetry.jsonl").exists():
        shutil.copy2(archive_dir / "telemetry.jsonl", run_dir / "ctx-telemetry.jsonl")
    if sequence_path:
        final_patch = run_dir / "agent.patch"
        snapshot_patch(agent_cwd, final_patch)
        issue_grades = []
        for i, (issue, issue_bundle) in enumerate(zip(tasks, bundles)):
            issue_dir = run_dir / f"grade-issue-{i:02d}"
            issue_dir.mkdir()
            snapshot = run_dir / f"issue-{i:02d}.patch"
            if snapshot.exists():
                snapshot_grade = grade_patch(issue, issue_bundle, prepared, snapshot, issue_dir, args.oracle_cap_seconds)
            else:
                receipt = retain_oracle_output(issue_dir, issue["oracle_cmd"], b"", b"", None, 0, executed=False)
                snapshot_grade = {"passed": False, "failure_class": "not_reached", "detail": "Issue not reached", **receipt}
            final_grade = grade_patch(issue, issue_bundle, prepared, final_patch, issue_dir / "final",
                                      args.oracle_cap_seconds)
            issue_records = [r for r in capture.records if r.get("issue_id") == issue["id"]]
            issue_metrics = summarize_events(issue_records, price, context_window or 1, model_key)
            issue_grades.append({"task_id": issue["id"], "snapshot": snapshot_grade,
                                 "final": final_grade, "metrics": issue_metrics})
        failure_class = sequence_failure_class(issue_grades)
        grade_result = {"passed": failure_class is None,
                        "failure_class": failure_class,
                        "issues": issue_grades,
                        "seconds": sum(g["snapshot"].get("seconds", 0) + g["final"].get("seconds", 0) for g in issue_grades)}
    else:
        grade_result = grade(task, bundle, prepared, workspace, run_dir, args.oracle_cap_seconds)
    if capture.stop_reason or model_error:
        grade_result["passed"] = False
        grade_result["failure_class"] = "timeout" if capture.stop_reason in ("wall_cap", "turn_cap", "token_cap", "cost_cap") else "infra_error"
    metrics = summarize_events(capture.records, price, context_window or 1, model_key)
    metrics["total_tokens"] = metrics["usage"]["totalTokens"]
    metrics["model_seconds"] = model_seconds  # whole in-session time (provider + tools + other)
    metrics["timing"] = timing_breakdown(capture.records, model_started_utc)
    metrics["grade_seconds"] = grade_result["seconds"]
    metrics["wall_seconds"] = time.monotonic() - started - warm["wall_seconds"]
    result = {"schema": 1, "kind": "live_gate_v1_run", "run_id": run_id,
              "task_id": sequence["id"] if sequence_path else task["id"], "arm": arm["name"],
              "variant": arm.get("variant", arm["name"]),
              "passed": grade_result["passed"], "grade": grade_result, "metrics": metrics,
              "warmup": warm, "metrics_including_warmup": metrics_with_warmup(metrics, warm),
              "stop_reason": capture.stop_reason, "model_error": model_error,
              "orphan_processes_killed": len(orphans),
              "context_window": context_window, "base_tree": base_tree,
              "manifest_sha256": sha(manifest_path), "oracle_artifacts": oracle_inventory(run_dir)}
    try:
        write_new(run_dir / "result.json", result)
    finally:
        for discard in (neutral_dir, run_dir / "grade", state_dir, archive_dir):
            if discard and discard.exists():
                force_rmtree(discard)
    print(json.dumps({"run_id": run_id, "task_id": result["task_id"], "arm": arm["name"], "passed": result["passed"],
                      "failure_class": grade_result["failure_class"], "tokens": metrics["total_tokens"],
                      "cost_usd": metrics["recomputed_cost_usd"],
                      "cost_including_warmup_usd": result["metrics_including_warmup"]["recomputed_cost_usd"],
                      "wall_seconds": metrics["wall_seconds"]}))


def summarize(args: argparse.Namespace) -> None:
    rows = [load_json(Path(p)) for p in args.result]
    for row in rows:
        if row.get("kind") != "live_gate_v1_run":
            raise ValueError("Only live Gate v1 results accepted")
    result = paired_summary(rows, args.baseline, args.treatment, seed=args.seed)
    write_new(Path(args.output), result)
    print(json.dumps({"tasks": result["task_count"], "delta": result["ratio_of_sums_delta_pct"]}))


def latin_order(arms: list[str], count: int, seed: int) -> list[list[str]]:
    """Seeded Williams-style order: rotations, then their reversals."""
    rng = random.Random(seed)
    shuffled = arms.copy()
    rng.shuffle(shuffled)
    rows = [[shuffled[(i + j) % len(shuffled)] for j in range(len(shuffled))]
            for i in range(len(shuffled))]
    rows += [list(reversed(row)) for row in rows]
    rng.shuffle(rows)
    return [rows[i % len(rows)] for i in range(count)]


def batch(args: argparse.Namespace) -> None:
    if not args.batch_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in args.batch_id):
        raise ValueError("Unsafe batch id")
    manifest_path = Path(args.manifest).resolve()
    manifest = verify_manifest(manifest_path)
    arms = [Path(p) for p in manifest["arms"]]
    if len(arms) != 3 or {load_json(p)["name"] for p in arms} != {"vanilla", "rtk", "stratum"}:
        raise ValueError("DEV batch requires all three frozen arms")
    tasks = [Path(p) for p in manifest["tasks"]]
    if not args.dry_run and any(BENCH / "tasks" / "dev" not in p.parents for p in tasks):
        raise ValueError("Live batch accepts DEV task bundles only")
    if args.arm_budget_usd <= 0 or args.total_budget_usd <= 0:
        raise ValueError("Batch budgets must be positive")
    rng = random.Random(manifest["order_seed"])
    rng.shuffle(tasks)
    arm_names = [load_json(p)["name"] for p in arms]
    arms_by_name = {load_json(p)["name"]: p for p in arms}
    orders = latin_order(arm_names, len(tasks), manifest["order_seed"])
    plan = []
    for task_index, (task_path, row) in enumerate(zip(tasks, orders)):
        for arm_name in row:
            plan.append({"task": str(task_path), "arm": str(arms_by_name[arm_name]),
                         "run_id": f"{args.batch_id}-{task_index:02d}-{arm_name}"})
    batch_dir = BENCH / "batches" / args.batch_id
    batch_dir.mkdir(parents=True, exist_ok=False)
    write_new(batch_dir / "plan.json", {"manifest": str(manifest_path),
                                        "manifest_sha256": sha(manifest_path),
                                        "seed": manifest["order_seed"], "latin_orders": orders,
                                        "arm_budget_usd": args.arm_budget_usd,
                                        "total_budget_usd": args.total_budget_usd,
                                        "dry_run": args.dry_run, "runs": plan})
    if args.dry_run:
        print(json.dumps({"dry_run": True, "plan": str(batch_dir / "plan.json"), "runs": len(plan)}))
        return
    spent = {name: 0.0 for name in arm_names}
    completed = []
    for item in plan:
        verify_manifest(manifest_path)
        arm_name = load_json(Path(item["arm"]))["name"]
        remaining_arm = args.arm_budget_usd - spent[arm_name]
        remaining_total = args.total_budget_usd - sum(spent.values())
        cap = min(args.max_cost_usd, remaining_arm, remaining_total)
        if cap <= 0.005:
            break
        run_args = argparse.Namespace(manifest=str(manifest_path), task=item["task"], sequence=None,
                                      arm=item["arm"], run_id=item["run_id"], prepared=None,
                                      max_turns=args.max_turns, max_tokens=args.max_tokens,
                                      max_cost_usd=cap, wall_cap_seconds=args.wall_cap_seconds,
                                      oracle_cap_seconds=args.oracle_cap_seconds,
                                      min_free_bytes=args.min_free_bytes)
        run(run_args)
        result_path = BENCH / "runs" / item["run_id"] / "result.json"
        result = load_json(result_path)
        spent[arm_name] += result["metrics_including_warmup"]["recomputed_cost_usd"]
        completed.append(result)
        write_new(batch_dir / f"receipt-{len(completed):02d}.json",
                  {"result": str(result_path), "result_sha256": sha(result_path),
                   "spent_by_arm_usd": spent.copy()})
    summary = {"completed": len(completed), "planned": len(plan), "spent_by_arm_usd": spent,
               "pairs": {}}
    for treatment in ("rtk", "stratum"):
        try:
            summary["pairs"][treatment] = paired_summary(completed, "vanilla", treatment,
                                                          seed=manifest["order_seed"])
        except ValueError as exc:
            summary["pairs"][treatment] = {"incomplete": str(exc)}
    write_new(batch_dir / "summary.json", summary)
    print(json.dumps({"batch_id": args.batch_id, "completed": len(completed), "spent_usd": sum(spent.values())}))


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    f = sub.add_parser("freeze")
    f.add_argument("--task", action="append", default=[])
    f.add_argument("--sequence", action="append", default=[])
    f.add_argument("--arm", action="append", required=True)
    f.add_argument("--price", required=True)
    f.add_argument("--order-seed", type=int, required=True)
    f.add_argument("--output", required=True)
    u = sub.add_parser("unlock")
    u.add_argument("--manifest", required=True)
    u.add_argument("--protocol", required=True)
    u.add_argument("--output", required=True)
    r = sub.add_parser("run")
    r.add_argument("--manifest", required=True)
    target = r.add_mutually_exclusive_group(required=True)
    target.add_argument("--task")
    target.add_argument("--sequence")
    r.add_argument("--arm", required=True)
    r.add_argument("--run-id", required=True)
    r.add_argument("--prepared")
    r.add_argument("--max-turns", type=int, default=20)
    r.add_argument("--max-tokens", type=int, default=250_000)
    r.add_argument("--max-cost-usd", type=float, default=0.25)
    r.add_argument("--wall-cap-seconds", type=float, default=600)
    r.add_argument("--oracle-cap-seconds", type=float, default=300)
    r.add_argument("--min-free-bytes", type=int, default=3_000_000_000)
    s = sub.add_parser("summarize")
    s.add_argument("--result", action="append", required=True)
    s.add_argument("--baseline", required=True)
    s.add_argument("--treatment", required=True)
    s.add_argument("--seed", type=int, default=84137)
    s.add_argument("--output", required=True)
    b = sub.add_parser("batch")
    b.add_argument("--manifest", required=True)
    b.add_argument("--batch-id", required=True)
    b.add_argument("--dry-run", action="store_true")
    b.add_argument("--arm-budget-usd", type=float, default=1.0)
    b.add_argument("--total-budget-usd", type=float, default=3.0)
    b.add_argument("--max-turns", type=int, default=20)
    b.add_argument("--max-tokens", type=int, default=250_000)
    b.add_argument("--max-cost-usd", type=float, default=0.25)
    b.add_argument("--wall-cap-seconds", type=float, default=600)
    b.add_argument("--oracle-cap-seconds", type=float, default=300)
    b.add_argument("--min-free-bytes", type=int, default=3_000_000_000)
    args = parser.parse_args()
    if args.action == "freeze": freeze(args)
    elif args.action == "run": run(args)
    elif args.action == "batch": batch(args)
    elif args.action == "unlock": unlock(args)
    else: summarize(args)


if __name__ == "__main__":
    main()
