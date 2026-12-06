"""Run a trusted package module in a child process with resource limits.

The child gets a CPU-time limit, an address-space limit and no core dumps,
set by ``_resource_bootstrap`` before the package or the worker module is
imported. The parent enforces a wall-clock deadline, sends SIGKILL to the
child's whole process group on timeout or interruption, and never changes its
own limits. If that signal cannot be sent, only the direct child is signalled
(grandchildren may then remain), and if the direct child cannot be reaped the
parent gives up rather than wait without bound.

This is a resource limit for trusted code, not a sandbox: it does not block
the network, the filesystem, or a hostile worker. Diagnostics are fixed
strings; no path, environment value, child output or exception text is
reported.

Types are exact: limits, ``module`` and the converted ``root`` must be the
built-in types themselves, not subclasses (``bool`` is never an int here).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time

from .errors import JLegalError


_MAX_LIMIT = 2**62
_MAX_WALL = 2**31
_MODULE = re.compile(r"jlegal_okf(\.[a-z_][a-z0-9_]*)+")
_BOOTSTRAP = Path(__file__).resolve().parent / "_resource_bootstrap.py"

_EXIT_SETUP = 70
_EXIT_MEMORY = 71


def _refuse(code: str) -> None:
    raise JLegalError(code) from None


def _exact_int(value: object) -> bool:
    return type(value) is int and 1 <= value <= _MAX_LIMIT


def _wall_ok(value: object) -> bool:
    if type(value) is not int and type(value) is not float:
        return False
    # Compare the range first: math.isfinite() overflows on huge ints.
    if not 0 < value <= _MAX_WALL:
        return False
    return type(value) is int or math.isfinite(value)


@dataclass(frozen=True)
class ResourceLimits:
    cpu_seconds: int = 60
    wall_seconds: int | float = 120.0
    address_space_bytes: int = 1073741824

    def __post_init__(self) -> None:
        if not (_exact_int(self.cpu_seconds) and _exact_int(self.address_space_bytes)
                and _wall_ok(self.wall_seconds)):
            _refuse("ISOLATED_LIMITS_INVALID")


def _check_supported() -> None:
    if sys.platform != "linux":
        _refuse("ISOLATED_UNSUPPORTED")
    try:
        import resource
    except ImportError:
        _refuse("ISOLATED_UNSUPPORTED")
    if not all(hasattr(resource, name) for name in ("RLIMIT_CPU", "RLIMIT_AS", "RLIMIT_CORE")):
        _refuse("ISOLATED_UNSUPPORTED")
    executable = sys.executable
    if not isinstance(executable, str) or not executable or not os.path.isabs(executable):
        _refuse("ISOLATED_UNSUPPORTED")


def _root_string(root: object) -> str:
    """Convert once; refuse anything but an existing, non-symlink directory.

    The decision is made on the spelling: the root must be absolute, must not
    be ``/``, and must not contain ``.`` or ``..`` components, so that no
    spelling (``link/``, ``link/.``, ``/.``) makes lstat follow a symlink in
    the final component. Trailing slashes are removed first. Symlinks in the
    parent directories are followed, as by any path lookup.
    """
    try:
        value = os.fspath(root)
    except Exception:
        _refuse("ISOLATED_PROTOCOL_INVALID")
    if type(value) is not str or "\x00" in value or not value.startswith("/"):
        _refuse("ISOLATED_PROTOCOL_INVALID")
    value = value.rstrip("/")
    if not value or any(part in (".", "..") for part in value.split("/")):
        _refuse("ISOLATED_PROTOCOL_INVALID")
    try:
        mode = os.lstat(value).st_mode
    except (OSError, ValueError):
        _refuse("ISOLATED_PROTOCOL_INVALID")
    if not stat.S_ISDIR(mode):
        _refuse("ISOLATED_PROTOCOL_INVALID")
    return value


def _diagnostic_for_returncode(returncode: int) -> str | None:
    if returncode == 0:
        return None
    if returncode == _EXIT_SETUP:
        return "ISOLATED_RESOURCE_SETUP_FAILED"
    if returncode == _EXIT_MEMORY:
        return "ISOLATED_MEMORY_LIMIT"
    if returncode == -signal.SIGXCPU:
        return "ISOLATED_CPU_LIMIT"
    # 1-69 (worker), 72 (unexpected), other codes and other signals. An
    # unexplained SIGKILL is not claimed to be a CPU or memory overrun.
    return "ISOLATED_CHILD_FAILED"


_REAP_GRACE_SECONDS = 5.0


def _is_interruption(exc: BaseException) -> bool:
    return not isinstance(exc, Exception)


def _stop_group(proc: subprocess.Popen) -> BaseException | None:
    """Kill the child's process group and reap the direct child.

    Returns the first interruption (a ``BaseException`` that is not an
    ``Exception``, such as ``KeyboardInterrupt``) seen while signalling or
    reaping, so that the caller can re-raise it. Reaping is retried after an
    interruption. Any other failure ends the attempt without raising. If no
    SIGKILL could be sent at all, reaping waits at most
    ``_REAP_GRACE_SECONDS`` and then gives up, so the parent cannot wait
    without bound for a child it failed to signal.
    """
    pending = None
    signalled = False
    for send in (lambda: os.killpg(proc.pid, signal.SIGKILL), proc.kill):
        try:
            send()
            signalled = True
            break
        except BaseException as exc:
            if _is_interruption(exc) and pending is None:
                pending = exc
    reap_deadline = time.monotonic() + _REAP_GRACE_SECONDS
    while True:
        try:
            if signalled:
                proc.wait()
            else:
                proc.wait(timeout=max(0.0, reap_deadline - time.monotonic()))
            return pending
        except BaseException as exc:
            if not _is_interruption(exc):
                return pending
            if pending is None:
                pending = exc
            if not signalled and time.monotonic() >= reap_deadline:
                return pending


def run_limited_python(module: str, root: str | os.PathLike, limits: ResourceLimits) -> None:
    """Run ``module`` with ``limits`` and return only if it exits with 0.

    Every failure is a ``JLegalError`` with a fixed diagnostic, raised with
    ``from None``: ``__cause__`` is None and ``__suppress_context__`` is True,
    so the standard traceback does not show the original exception.

    The wall-clock deadline starts just before the child is started, so the
    start-up time counts against ``wall_seconds``. A run that ends at or after
    the deadline is a timeout even if the child exited with 0; the process
    group is signalled in that case too. A failure of the wait itself is
    ``ISOLATED_CHILD_FAILED``. An interruption of the parent itself, including
    one that arrives while the group is being ended, is re-raised unchanged
    after the group has been signalled and the child reaped.

    Ending the group is best effort: if SIGKILL cannot be sent to the group,
    only the direct child is signalled and grandchildren may remain; if no
    signal can be sent, reaping is abandoned after a few seconds; any other
    failure to reap is not retried. The diagnostic is the same in every case.

    ``limits`` must be a ``ResourceLimits`` instance, not a subclass, so that
    the values checked in ``__post_init__`` are the values used.
    """
    if type(limits) is not ResourceLimits:
        _refuse("ISOLATED_LIMITS_INVALID")
    _check_supported()
    if type(module) is not str or not _MODULE.fullmatch(module):
        _refuse("ISOLATED_PROTOCOL_INVALID")
    root_str = _root_string(root)

    command = [
        sys.executable, "-I", "-B", str(_BOOTSTRAP),
        str(limits.cpu_seconds), str(limits.address_space_bytes), module, root_str,
    ]
    env = {
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TZ": "UTC",
        "PATH": "/usr/bin:/bin",
        "TMPDIR": root_str,
    }
    deadline = time.monotonic() + limits.wall_seconds
    try:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            cwd=root_str,
            close_fds=True,
            start_new_session=True,
            shell=False,
        )
    except OSError:
        _refuse("ISOLATED_CHILD_FAILED")

    outcome = None  # None: exited in time; else a fixed diagnostic
    interruption = None
    try:
        proc.wait(timeout=max(0.0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        outcome = "ISOLATED_WALL_TIMEOUT"
    except BaseException as exc:
        if _is_interruption(exc):
            interruption = exc
        else:
            outcome = "ISOLATED_CHILD_FAILED"
    if outcome is None and interruption is None and time.monotonic() >= deadline:
        outcome = "ISOLATED_WALL_TIMEOUT"
    # Handled outside the except blocks so that no exception (whose text may
    # hold the command and its paths) becomes the context of what follows.
    if outcome is not None or interruption is not None:
        late = _stop_group(proc)
        if interruption is None:
            interruption = late
        if interruption is not None:
            raise interruption
        _refuse(outcome)

    diagnostic = _diagnostic_for_returncode(proc.returncode)
    if diagnostic is not None:
        _refuse(diagnostic)
