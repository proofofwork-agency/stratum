"""Fail-closed process lease for a trusted, single-host workspace (POSIX)."""

from contextlib import contextmanager
import os
from pathlib import Path

from .core import StratumError


@contextmanager
def workspace_lease(root: Path):
    # Root-wide serialization is deliberately conservative. This is not a
    # distributed lease or an OS sandbox, and doesn't lock arbitrary external tools.
    if os.name != "posix":
        raise StratumError("Workflow execution leases currently require POSIX")
    import fcntl
    directory = root / ".stratum"
    if directory.is_symlink():
        raise StratumError("Workflow lease directory must not be a symlink")
    directory.mkdir(exist_ok=True)
    path = directory / "execution.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise StratumError("Another Stratum execution holds this workspace lease") from exc
        yield
    finally:
        os.close(fd)
