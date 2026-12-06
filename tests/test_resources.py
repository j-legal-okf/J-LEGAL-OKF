"""Resource-limited child execution, using synthetic probes and small limits."""

import enum
import json
import os
import signal
import subprocess
import sys
import time
import types

import pytest

if sys.platform != "linux":
    # resource, SIGXCPU and the bootstrap module are Unix-only: skip before importing them.
    pytest.skip("Linux resource-limit contract", allow_module_level=True)

from jlegal_okf.errors import JLegalError
from jlegal_okf import _resource_bootstrap as bootstrap
from jlegal_okf import resources
from jlegal_okf.resources import ResourceLimits, run_limited_python


PROBE = "jlegal_okf._resource_probe"
BOOTSTRAP = os.path.abspath(bootstrap.__file__)
MiB = 1024 * 1024


def _error(code, operation):
    with pytest.raises(JLegalError) as caught:
        operation()
    assert str(caught.value) == code
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__ is True
    return caught.value


def _root(tmp_path, mode):
    root = tmp_path / "root"
    root.mkdir()
    (root / "probe.json").write_text(json.dumps({"mode": mode}), encoding="utf-8")
    return root


def _limits(cpu=5, wall=20, memory=512 * MiB):
    return ResourceLimits(cpu_seconds=cpu, wall_seconds=wall, address_space_bytes=memory)


def _parent_limits():
    import resource
    return tuple(resource.getrlimit(r) for r in (resource.RLIMIT_CPU, resource.RLIMIT_AS, resource.RLIMIT_CORE))


def _grandchild(root):
    """The (pid, start time) the probe published, or None if not published."""
    try:
        pid, start = (root / "grandchild.pid").read_text(encoding="ascii").split()
        return int(pid), start
    except (OSError, ValueError):
        return None


def _ended(identity):
    """True once the process is gone, a zombie (it is not our child to reap),
    or its pid now belongs to another process (different start time)."""
    pid, start = identity
    try:
        with open(f"/proc/{pid}/stat", encoding="ascii") as handle:
            fields = handle.read().rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError):
        # Gone before open, or reaped between open and read (ESRCH on read).
        return True
    return fields[0] == "Z" or fields[19] != start


def _wait_ended(identity, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if _ended(identity):
            return True
        time.sleep(0.05)
    return _ended(identity)


def _wait_published(root, seconds=20.0):
    deadline = time.monotonic() + seconds
    while _grandchild(root) is None and time.monotonic() < deadline:
        time.sleep(0.05)


@pytest.fixture
def reap_grandchild():
    """Register a root before running; at teardown (also after a failure), kill
    the grandchild the probe recorded there only if that same process (pid and
    start time) is still running."""
    roots = []
    yield roots
    for root in roots:
        identity = _grandchild(root)
        if identity is None or _ended(identity):
            continue
        try:
            os.kill(identity[0], signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


class RecordingPopen(subprocess.Popen):
    """A real Popen that records its arguments and the last instance."""

    calls = []
    instances = []

    def __init__(self, *args, **kwargs):
        RecordingPopen.calls.append((args, kwargs))
        super().__init__(*args, **kwargs)
        RecordingPopen.instances.append(self)


@pytest.fixture
def recording(monkeypatch):
    RecordingPopen.calls = []
    RecordingPopen.instances = []
    monkeypatch.setattr(resources.subprocess, "Popen", RecordingPopen)
    return RecordingPopen


# ---- 1. limits ---------------------------------------------------------------


def test_default_limits():
    limits = ResourceLimits()
    assert (limits.cpu_seconds, limits.wall_seconds, limits.address_space_bytes) == (60, 120.0, 1073741824)


@pytest.mark.parametrize("field", ["cpu_seconds", "address_space_bytes"])
@pytest.mark.parametrize("value", [True, 0, -1, 1.0, "1", 2**62 + 1, 1 << 2000])
def test_integer_limits_are_checked(field, value):
    _error("ISOLATED_LIMITS_INVALID", lambda: ResourceLimits(**{field: value}))


@pytest.mark.parametrize("value", [True, 0, -1, float("nan"), float("inf"), float("-inf"), "1", 2**31 + 1, 1 << 2000])
def test_wall_limit_is_checked(value):
    _error("ISOLATED_LIMITS_INVALID", lambda: ResourceLimits(wall_seconds=value))


class IntSubclass(int):
    pass


@pytest.mark.parametrize("field", ["cpu_seconds", "address_space_bytes", "wall_seconds"])
def test_limit_subclasses_are_refused(field):
    _error("ISOLATED_LIMITS_INVALID", lambda: ResourceLimits(**{field: IntSubclass(5)}))


def test_limits_subclass_is_refused(tmp_path, no_popen):
    class Looser(ResourceLimits):
        def __post_init__(self):
            pass

    loose = Looser(cpu_seconds=0)
    _error("ISOLATED_LIMITS_INVALID", lambda: run_limited_python(PROBE, _root(tmp_path, "ok"), loose))
    assert no_popen == []


def test_limit_boundaries_are_accepted():
    ResourceLimits(cpu_seconds=2**62, address_space_bytes=2**62, wall_seconds=2**31)
    ResourceLimits(wall_seconds=0.001)
    ResourceLimits(cpu_seconds=1, address_space_bytes=1, wall_seconds=1)


def test_run_requires_resource_limits(tmp_path, recording):
    root = _root(tmp_path, "ok")
    _error("ISOLATED_LIMITS_INVALID", lambda: run_limited_python(PROBE, root, (5, 20, 512 * MiB)))
    assert recording.calls == []


# ---- 2-3. normal run, environment and limits seen by the child ------------------


def test_ok_run_and_popen_arguments(tmp_path, recording):
    root = _root(tmp_path, "ok")
    assert run_limited_python(PROBE, root, _limits()) is None
    assert (root / "done").read_bytes() == b"done"
    (args, kwargs), = recording.calls
    command = args[0]
    assert command[:4] == [sys.executable, "-I", "-B", BOOTSTRAP]
    assert command[4:] == ["5", str(512 * MiB), PROBE, str(root)]
    assert kwargs["cwd"] == str(root)
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is subprocess.DEVNULL
    assert kwargs["stderr"] is subprocess.DEVNULL
    assert kwargs["close_fds"] is True
    assert kwargs["start_new_session"] is True
    assert kwargs.get("shell", False) is False
    assert "preexec_fn" not in kwargs
    assert sorted(kwargs["env"]) == ["LANG", "LC_ALL", "PATH", "TMPDIR", "TZ"]
    assert recording.instances[0].returncode == 0


def test_child_sees_its_limits_and_a_minimal_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("JLEGAL_DUMMY_PARENT", "dummy")
    root = _root(tmp_path, "report")
    before = _parent_limits()
    run_limited_python(PROBE, root, _limits(cpu=7, memory=256 * MiB))
    assert _parent_limits() == before
    report = json.loads((root / "report.json").read_text(encoding="utf-8"))
    assert report["cpu"] == [7, 8]
    assert report["as"] == [256 * MiB, 256 * MiB]
    assert report["core"] == [0, 0]
    assert set(report["env_names"]) == {"LANG", "LC_ALL", "TZ", "PATH", "TMPDIR"}
    assert report["tmpdir_is_root"] is True
    assert report["fixed_values_match"] is True
    assert report["isolated"] == 1
    assert report["dont_write_bytecode"] == 1
    assert report["new_session"] is True
    assert report["cwd_is_root"] is True


class OnceOnlyPath:
    """A PathLike that only works once: the root must be converted exactly once."""

    def __init__(self, path):
        self.path = str(path)
        self.used = 0

    def __fspath__(self):
        self.used += 1
        if self.used > 1:
            raise RuntimeError("dummy-detail")
        return self.path


def test_pathlike_root_is_converted_once(tmp_path):
    root = _root(tmp_path, "ok")
    run_limited_python(PROBE, OnceOnlyPath(root), _limits())
    assert (root / "done").read_bytes() == b"done"


# ---- 4-9. limits and failures ------------------------------------------------


def test_cpu_limit(tmp_path, recording):
    root = _root(tmp_path, "spin")
    before = _parent_limits()
    _error("ISOLATED_CPU_LIMIT", lambda: run_limited_python(PROBE, root, _limits(cpu=1, wall=20)))
    assert _parent_limits() == before
    assert recording.instances[0].returncode == -signal.SIGXCPU


def test_ignored_sigxcpu_ends_at_the_hard_limit(tmp_path, recording):
    root = _root(tmp_path, "ignore_xcpu")
    before = _parent_limits()
    _error("ISOLATED_CHILD_FAILED", lambda: run_limited_python(PROBE, root, _limits(cpu=1, wall=20)))
    assert _parent_limits() == before
    assert recording.instances[0].returncode == -signal.SIGKILL


def test_memory_limit(tmp_path):
    root = _root(tmp_path, "alloc")
    before = _parent_limits()
    _error("ISOLATED_MEMORY_LIMIT", lambda: run_limited_python(PROBE, root, _limits(memory=256 * MiB)))
    assert _parent_limits() == before


def test_wall_timeout(tmp_path, recording):
    root = _root(tmp_path, "sleep")
    before = _parent_limits()
    started = time.monotonic()
    _error("ISOLATED_WALL_TIMEOUT", lambda: run_limited_python(PROBE, root, _limits(wall=0.5)))
    assert time.monotonic() - started < 10
    assert _parent_limits() == before
    assert recording.instances[0].returncode is not None


def test_timeout_ends_the_process_group(tmp_path, monkeypatch, reap_grandchild):
    root = _root(tmp_path, "spawn_sleep")
    reap_grandchild.append(root)
    holder = []

    class AfterPublish(subprocess.Popen):
        """Start the timed wait only once the grandchild is published, so that
        a slow start cannot make the test fail; the deadline still expires."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            holder.append(self)

        def wait(self, timeout=None):
            if timeout is not None:
                _wait_published(root)
            return super().wait(timeout)

    monkeypatch.setattr(resources.subprocess, "Popen", AfterPublish)
    _error("ISOLATED_WALL_TIMEOUT", lambda: run_limited_python(PROBE, root, _limits(wall=2)))
    # The direct child was killed (not left to exit after its 30 s sleep) and reaped.
    assert holder[0].returncode == -signal.SIGKILL
    identity = _grandchild(root)
    assert identity is not None
    assert _wait_ended(identity)


@pytest.mark.parametrize("mode", ["raise", "exit3", "exit71", "exit_str", "exit_false", "exit_float", "exit_intenum"])
def test_worker_failures(tmp_path, mode):
    root = _root(tmp_path, mode)
    _error("ISOLATED_CHILD_FAILED", lambda: run_limited_python(PROBE, root, _limits()))


@pytest.mark.parametrize("mode", ["exit_zero", "exit_none"])
def test_worker_clean_exits(tmp_path, mode):
    root = _root(tmp_path, mode)
    assert run_limited_python(PROBE, root, _limits()) is None


@pytest.mark.parametrize(
    ("mode", "code"),
    [("raise", 72), ("exit3", 3), ("exit71", 72), ("exit_str", 72), ("exit_false", 72),
     ("exit_float", 72), ("exit_intenum", 72), ("exit_zero", 0), ("exit_none", 0), ("ok", 0)],
)
def test_bootstrap_exit_codes_and_silence(tmp_path, mode, code):
    root = _root(tmp_path, mode)
    run = subprocess.run(
        [sys.executable, "-I", "-B", BOOTSTRAP, "5", str(512 * MiB), PROBE, str(root)],
        capture_output=True, timeout=60, cwd=root,
        env={"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin"},
    )
    assert run.returncode == code
    assert run.stdout == b"" and run.stderr == b""


# ---- 10. reserved codes ------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["5", str(512 * MiB), PROBE],
        ["5", str(512 * MiB), PROBE, "/", "extra"],
        ["0", str(512 * MiB), PROBE, "/"],
        ["1.5", str(512 * MiB), PROBE, "/"],
        ["-1", str(512 * MiB), PROBE, "/"],
        ["１", str(512 * MiB), PROBE, "/"],
        ["5", "0", PROBE, "/"],
        ["5", str(2**62 + 1), PROBE, "/"],
        ["5", str(512 * MiB), "os", "/"],
        ["5", str(512 * MiB), PROBE, "relative"],
        ["1" * 5000, str(512 * MiB), PROBE, "/"],
        ["0" * 100 + "5", str(512 * MiB), PROBE, "/"],
        ["05", str(512 * MiB), PROBE, "/"],
        ["5", "9" * 20, PROBE, "/"],
    ],
)
def test_bootstrap_rejects_bad_arguments(argv):
    run = subprocess.run([sys.executable, "-I", "-B", BOOTSTRAP, *argv], capture_output=True, timeout=60)
    assert run.returncode == 70
    assert run.stdout == b"" and run.stderr == b""


class FakeSetup:
    """Record limit-setup calls in order; fail the call at index ``fail_at``."""

    def __init__(self, fail_at=None, error=None):
        self.fail_at = fail_at
        self.error = error or OSError("dummy-detail")
        self.calls = []

    def _op(self, name):
        def call(*args):
            self.calls.append((name, args))
            if len(self.calls) - 1 == self.fail_at:
                raise self.error
        return call

    def install(self, monkeypatch):
        monkeypatch.setattr(bootstrap.signal, "signal", self._op("signal"))
        monkeypatch.setattr(bootstrap.signal, "pthread_sigmask", self._op("pthread_sigmask"))
        monkeypatch.setattr(bootstrap.resource, "setrlimit", self._op("setrlimit"))


@pytest.mark.parametrize("fail_at", [0, 1, 2, 3, 4])
@pytest.mark.parametrize("error", [OSError("dummy-detail"), ValueError("dummy-detail"), KeyboardInterrupt()])
def test_bootstrap_setup_failure_returns_70(tmp_path, monkeypatch, fail_at, error):
    # 0 signal, 1 pthread_sigmask, 2 RLIMIT_CORE, 3 RLIMIT_AS, 4 RLIMIT_CPU
    fake = FakeSetup(fail_at, error)
    fake.install(monkeypatch)
    ran = []
    import runpy
    monkeypatch.setattr(runpy, "run_module", lambda *a, **k: ran.append(a))
    try:
        result = bootstrap.main(["5", "268435456", PROBE, str(tmp_path)])
    except BaseException as escaped:  # an escaping KeyboardInterrupt would stop pytest
        pytest.fail(f"setup failure escaped main(): {type(escaped).__name__}")
    assert result == 70
    assert len(fake.calls) == fail_at + 1
    assert ran == []


def test_bootstrap_setup_order_and_arguments(tmp_path, monkeypatch):
    fake = FakeSetup()
    fake.install(monkeypatch)
    # Stop right after setup: an invalid module name is checked after the limits.
    assert bootstrap.main(["5", "268435456", "jlegal_okf.X", str(tmp_path)]) == 70
    import resource
    assert fake.calls == [
        ("signal", (signal.SIGXCPU, signal.SIG_DFL)),
        ("pthread_sigmask", (signal.SIG_UNBLOCK, {signal.SIGXCPU})),
        ("setrlimit", (resource.RLIMIT_CORE, (0, 0))),
        ("setrlimit", (resource.RLIMIT_AS, (268435456, 268435456))),
        ("setrlimit", (resource.RLIMIT_CPU, (5, 6))),
    ]


def _no_memory(*args, **kwargs):
    raise MemoryError


def test_bootstrap_memory_error_in_the_worker_is_71(tmp_path, monkeypatch):
    FakeSetup().install(monkeypatch)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "argv", list(sys.argv))
    import runpy
    monkeypatch.setattr(runpy, "run_module", _no_memory)
    assert bootstrap.main(["5", "268435456", PROBE, str(tmp_path)]) == 71


def test_bootstrap_memory_error_while_preparing_is_71(tmp_path, monkeypatch):
    # After the limits and before the worker: building the package path.
    FakeSetup().install(monkeypatch)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "argv", list(sys.argv))
    import pathlib
    import runpy
    ran = []
    monkeypatch.setattr(runpy, "run_module", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(pathlib.Path, "resolve", _no_memory)
    assert bootstrap.main(["5", "268435456", PROBE, str(tmp_path)]) == 71
    assert ran == []


@pytest.mark.parametrize("code", [0, None, 3])
def test_bootstrap_exit_while_preparing_is_72(tmp_path, monkeypatch, code):
    # A SystemExit before the worker ran is not the worker's exit value.
    FakeSetup().install(monkeypatch)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "argv", list(sys.argv))
    import pathlib
    import runpy
    ran = []
    monkeypatch.setattr(runpy, "run_module", lambda *a, **k: ran.append(a))

    def leave(*args, **kwargs):
        raise SystemExit(code)

    monkeypatch.setattr(pathlib.Path, "resolve", leave)
    assert bootstrap.main(["5", "268435456", PROBE, str(tmp_path)]) == 72
    assert ran == []


# ---- 11. classification -------------------------------------------------------


@pytest.mark.parametrize(
    ("returncode", "diagnostic"),
    [
        (0, None),
        (70, "ISOLATED_RESOURCE_SETUP_FAILED"),
        (71, "ISOLATED_MEMORY_LIMIT"),
        (-signal.SIGXCPU, "ISOLATED_CPU_LIMIT"),
        (72, "ISOLATED_CHILD_FAILED"),
        (1, "ISOLATED_CHILD_FAILED"),
        (3, "ISOLATED_CHILD_FAILED"),
        (69, "ISOLATED_CHILD_FAILED"),
        (-signal.SIGKILL, "ISOLATED_CHILD_FAILED"),
        (-signal.SIGTERM, "ISOLATED_CHILD_FAILED"),
    ],
)
def test_returncode_classification(returncode, diagnostic):
    assert resources._diagnostic_for_returncode(returncode) == diagnostic


# ---- 13. refusals before any child starts ------------------------------------


@pytest.fixture
def no_popen(monkeypatch):
    calls = []

    def fake(*args, **kwargs):
        calls.append(args)
        raise AssertionError("Popen must not be called")

    monkeypatch.setattr(resources.subprocess, "Popen", fake)
    return calls


def test_unsupported_platform(tmp_path, monkeypatch, no_popen):
    root = _root(tmp_path, "ok")
    monkeypatch.setattr(resources.sys, "platform", "darwin")
    _error("ISOLATED_UNSUPPORTED", lambda: run_limited_python(PROBE, root, _limits()))
    assert no_popen == []


@pytest.mark.parametrize("executable", ["", "python3"])
def test_unusable_interpreter(tmp_path, monkeypatch, no_popen, executable):
    root = _root(tmp_path, "ok")
    monkeypatch.setattr(resources.sys, "executable", executable)
    _error("ISOLATED_UNSUPPORTED", lambda: run_limited_python(PROBE, root, _limits()))
    assert no_popen == []


def test_missing_resource_module(tmp_path, monkeypatch, no_popen):
    root = _root(tmp_path, "ok")
    monkeypatch.setitem(sys.modules, "resource", None)
    _error("ISOLATED_UNSUPPORTED", lambda: run_limited_python(PROBE, root, _limits()))
    assert no_popen == []


def test_resource_module_without_address_space_limit(tmp_path, monkeypatch, no_popen):
    root = _root(tmp_path, "ok")
    monkeypatch.setitem(sys.modules, "resource", types.SimpleNamespace(RLIMIT_CPU=0, RLIMIT_CORE=4))
    _error("ISOLATED_UNSUPPORTED", lambda: run_limited_python(PROBE, root, _limits()))
    assert no_popen == []


class StrSubclass(str):
    pass


@pytest.mark.parametrize("module", ["os", "jlegal_okf", "jlegal_okf..x", "jlegal_okf.X", 1, "jlegal_okf.x\n",
                                    StrSubclass(PROBE)])
def test_invalid_module(tmp_path, no_popen, module):
    root = _root(tmp_path, "ok")
    _error("ISOLATED_PROTOCOL_INVALID", lambda: run_limited_python(module, root, _limits()))
    assert no_popen == []


class FailingPath:
    def __fspath__(self):
        raise RuntimeError("dummy-detail")


def test_invalid_roots(tmp_path, monkeypatch, no_popen):
    root = _root(tmp_path, "ok")
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)
    file = tmp_path / "file"
    file.write_bytes(b"x")
    (tmp_path / "x").mkdir()  # so that only the spelling check refuses x/../root
    monkeypatch.chdir(tmp_path)
    for bad in ["root", str(tmp_path / "missing"), str(file), str(link), str(link) + "/",
                str(link) + "//", str(link) + "/.", "/", "/.", "//", str(root) + "/.",
                str(root) + "/./", str(tmp_path) + "/x/../root", bytes(root), FailingPath(), 7,
                str(root) + "\x00", StrSubclass(str(root))]:
        caught = _error("ISOLATED_PROTOCOL_INVALID", lambda: run_limited_python(PROBE, bad, _limits()))
        assert "dummy-detail" not in str(caught)
    assert no_popen == []


def test_trailing_slash_on_a_real_directory_is_accepted(tmp_path):
    root = _root(tmp_path, "ok")
    run_limited_python(PROBE, str(root) + "/", _limits())
    assert (root / "done").read_bytes() == b"done"


# ---- 14-15b. interruption, start failure, ordering ---------------------------


def test_parent_interruption_ends_the_group(tmp_path, monkeypatch, reap_grandchild):
    root = _root(tmp_path, "spawn_sleep")
    reap_grandchild.append(root)
    holder = []

    class InterruptOnce(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            holder.append(self)
            self.interrupted = False

        def wait(self, timeout=None):
            if timeout is not None and not self.interrupted:
                self.interrupted = True
                _wait_published(root)
                raise KeyboardInterrupt
            return super().wait(timeout)

    monkeypatch.setattr(resources.subprocess, "Popen", InterruptOnce)
    started = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        run_limited_python(PROBE, root, _limits(wall=20))
    assert holder[0].returncode == -signal.SIGKILL
    assert time.monotonic() - started < 25  # well before the 30 s natural exit
    identity = _grandchild(root)
    assert identity is not None
    assert _wait_ended(identity)


def test_start_failure(tmp_path, monkeypatch):
    root = _root(tmp_path, "ok")

    def fail(*args, **kwargs):
        raise OSError("dummy-detail")

    monkeypatch.setattr(resources.subprocess, "Popen", fail)
    caught = _error("ISOLATED_CHILD_FAILED", lambda: run_limited_python(PROBE, root, _limits()))
    assert "dummy-detail" not in str(caught)


class ScriptedPopen:
    """A fake child: wait() follows a script; killpg/kill are recorded, not sent."""

    script = []
    instances = []
    on_start = None
    kill_error = None

    def __init__(self, *args, **kwargs):
        if ScriptedPopen.on_start is not None:
            ScriptedPopen.on_start()
        self.pid = 999999
        self.returncode = None
        self.waits = []
        self.kills = 0
        ScriptedPopen.instances.append(self)

    def kill(self):
        self.kills += 1
        if ScriptedPopen.kill_error is not None:
            raise ScriptedPopen.kill_error

    def wait(self, timeout=None):
        if not ScriptedPopen.script:
            # Out of script: record it and end normally, so that a retry loop
            # cannot spin; tests check the number of waits.
            self.waits.append((timeout, "overflow"))
            self.returncode = -signal.SIGKILL
            return self.returncode
        step = ScriptedPopen.script.pop(0)
        self.waits.append((timeout, step))
        if isinstance(step, BaseException):
            raise step
        self.returncode = step
        return step


@pytest.fixture
def scripted(monkeypatch):
    ScriptedPopen.instances = []
    ScriptedPopen.on_start = None
    ScriptedPopen.kill_error = None
    # A fixed clock: the real one could make the remaining time 0 on a slow runner.
    monkeypatch.setattr(resources.time, "monotonic", lambda: 100.0)
    killed = []
    monkeypatch.setattr(resources.subprocess, "Popen", ScriptedPopen)
    monkeypatch.setattr(resources.os, "killpg", lambda pid, sig: killed.append((pid, sig)))
    return killed


def test_interruption_while_reaping_after_a_timeout_is_re_raised(tmp_path, scripted):
    root = _root(tmp_path, "ok")
    interrupt = KeyboardInterrupt()
    ScriptedPopen.script = [subprocess.TimeoutExpired("x", 1), interrupt, -signal.SIGKILL]
    with pytest.raises(KeyboardInterrupt) as caught:
        run_limited_python(PROBE, root, _limits(wall=1))
    assert caught.value is interrupt
    assert caught.value.__context__ is None
    proc, = ScriptedPopen.instances
    assert proc.returncode == -signal.SIGKILL


def test_a_reaping_error_is_not_retried_forever(tmp_path, scripted):
    root = _root(tmp_path, "ok")
    ScriptedPopen.script = [subprocess.TimeoutExpired("x", 1), ChildProcessError("dummy-detail")]
    caught = _error("ISOLATED_WALL_TIMEOUT", lambda: run_limited_python(PROBE, root, _limits(wall=1)))
    assert "dummy-detail" not in str(caught)
    proc, = ScriptedPopen.instances
    assert len(proc.waits) == 2


def test_a_failing_group_kill_still_reaps(tmp_path, monkeypatch, scripted):
    root = _root(tmp_path, "ok")

    def denied(pid, sig):
        raise PermissionError("dummy-detail")

    monkeypatch.setattr(resources.os, "killpg", denied)
    ScriptedPopen.script = [subprocess.TimeoutExpired("x", 1), -signal.SIGKILL]
    caught = _error("ISOLATED_WALL_TIMEOUT", lambda: run_limited_python(PROBE, root, _limits(wall=1)))
    assert caught.__context__ is None
    proc, = ScriptedPopen.instances
    assert proc.kills == 1
    assert proc.returncode == -signal.SIGKILL


def test_success_observed_after_the_deadline_is_a_timeout(tmp_path, monkeypatch, scripted):
    root = _root(tmp_path, "ok")
    clock = iter([100.0, 100.0, 102.0, 102.0])  # start, before wait, after wait, reap (wall=1)
    monkeypatch.setattr(resources.time, "monotonic", lambda: next(clock))
    ScriptedPopen.script = [0]
    _error("ISOLATED_WALL_TIMEOUT", lambda: run_limited_python(PROBE, root, _limits(wall=1)))
    proc, = ScriptedPopen.instances
    # The group is ended on this path too: a grandchild may still be running.
    assert scripted == [(999999, signal.SIGKILL)]
    assert proc.waits == [(1.0, 0), (None, "overflow")]


def test_start_up_time_counts_against_the_deadline(tmp_path, monkeypatch, scripted):
    root = _root(tmp_path, "ok")
    now = [100.0]
    monkeypatch.setattr(resources.time, "monotonic", lambda: now[0])
    ScriptedPopen.on_start = lambda: now.__setitem__(0, now[0] + 0.4)  # starting takes 0.4 s
    ScriptedPopen.script = [0]
    assert run_limited_python(PROBE, root, _limits(wall=1)) is None
    proc, = ScriptedPopen.instances
    assert proc.waits[0][0] == pytest.approx(0.6)


def test_a_failing_first_wait_is_child_failed(tmp_path, scripted):
    root = _root(tmp_path, "ok")
    ScriptedPopen.script = [ChildProcessError("dummy-detail"), -signal.SIGKILL]
    caught = _error("ISOLATED_CHILD_FAILED", lambda: run_limited_python(PROBE, root, _limits(wall=1)))
    assert "dummy-detail" not in str(caught)
    assert caught.__context__ is None
    assert scripted == [(999999, signal.SIGKILL)]
    proc, = ScriptedPopen.instances
    assert [timeout for timeout, _ in proc.waits] == [1, None]  # reaped after the signal
    assert proc.returncode == -signal.SIGKILL


def test_interruption_in_the_fallback_kill_still_reaps(tmp_path, monkeypatch, scripted):
    root = _root(tmp_path, "ok")
    interrupt = KeyboardInterrupt()

    def denied(pid, sig):
        raise PermissionError("dummy-detail")

    monkeypatch.setattr(resources.os, "killpg", denied)
    ScriptedPopen.kill_error = interrupt
    ScriptedPopen.script = [subprocess.TimeoutExpired("x", 1), -signal.SIGKILL]
    with pytest.raises(KeyboardInterrupt) as caught:
        run_limited_python(PROBE, root, _limits(wall=1))
    assert caught.value is interrupt
    proc, = ScriptedPopen.instances
    assert proc.kills == 1
    assert len(proc.waits) == 2 and proc.waits[1][0] is not None  # bounded: no signal was sent
    assert proc.returncode == -signal.SIGKILL


def test_bounded_reaping_ends_despite_repeated_interruptions(tmp_path, monkeypatch, scripted):
    root = _root(tmp_path, "ok")
    now = [100.0]
    monkeypatch.setattr(resources.time, "monotonic", lambda: now[0])

    def denied(pid, sig):
        raise PermissionError("dummy-detail")

    class LateInterrupt(KeyboardInterrupt):
        pass

    first = LateInterrupt()

    def interrupt_late():
        now[0] += 10.0  # past the reaping grace period
        return first

    monkeypatch.setattr(resources.os, "killpg", denied)
    ScriptedPopen.kill_error = PermissionError("dummy-detail")
    ScriptedPopen.script = [subprocess.TimeoutExpired("x", 1)]
    original_wait = ScriptedPopen.wait

    def wait(self, timeout=None):
        if len(self.waits) >= 4:  # a loop that ignores the grace period: stop it, fail below
            self.waits.append((timeout, "overflow"))
            self.returncode = -signal.SIGKILL
            return self.returncode
        if self.waits:  # reaping: interrupted, and time runs past the grace period
            self.waits.append((timeout, "interrupted"))
            raise interrupt_late()
        return original_wait(self, timeout)

    monkeypatch.setattr(ScriptedPopen, "wait", wait)
    with pytest.raises(LateInterrupt) as caught:
        run_limited_python(PROBE, root, _limits(wall=1))
    assert caught.value is first
    proc, = ScriptedPopen.instances
    assert len(proc.waits) == 2  # gave up after the grace period


def test_interruption_while_killing_the_group_still_reaps(tmp_path, monkeypatch, scripted):
    root = _root(tmp_path, "ok")
    interrupt = KeyboardInterrupt()

    def interrupted(pid, sig):
        raise interrupt

    monkeypatch.setattr(resources.os, "killpg", interrupted)
    ScriptedPopen.script = [subprocess.TimeoutExpired("x", 1), -signal.SIGKILL]
    with pytest.raises(KeyboardInterrupt) as caught:
        run_limited_python(PROBE, root, _limits(wall=1))
    assert caught.value is interrupt
    proc, = ScriptedPopen.instances
    assert proc.kills == 1
    assert proc.returncode == -signal.SIGKILL


def test_interruption_while_killing_keeps_the_first_interruption(tmp_path, monkeypatch, scripted):
    root = _root(tmp_path, "ok")
    first, second = KeyboardInterrupt(), KeyboardInterrupt()

    def interrupted(pid, sig):
        raise second

    monkeypatch.setattr(resources.os, "killpg", interrupted)
    ScriptedPopen.script = [first, -signal.SIGKILL]
    with pytest.raises(KeyboardInterrupt) as caught:
        run_limited_python(PROBE, root, _limits(wall=1))
    assert caught.value is first
    proc, = ScriptedPopen.instances
    assert proc.returncode == -signal.SIGKILL


def test_reaping_is_bounded_when_no_signal_could_be_sent(tmp_path, monkeypatch, scripted):
    root = _root(tmp_path, "ok")

    def denied(pid, sig):
        raise PermissionError("dummy-detail")

    monkeypatch.setattr(resources.os, "killpg", denied)
    ScriptedPopen.kill_error = PermissionError("dummy-detail")
    ScriptedPopen.script = [subprocess.TimeoutExpired("x", 1), subprocess.TimeoutExpired("x", 5)]
    caught = _error("ISOLATED_WALL_TIMEOUT", lambda: run_limited_python(PROBE, root, _limits(wall=1)))
    assert caught.__context__ is None
    proc, = ScriptedPopen.instances
    assert proc.kills == 1
    assert len(proc.waits) == 2
    reap_timeout = proc.waits[1][0]
    assert reap_timeout is not None and 0 < reap_timeout <= resources._REAP_GRACE_SECONDS


def test_success_before_the_deadline_is_success(tmp_path, monkeypatch, scripted):
    root = _root(tmp_path, "ok")
    clock = iter([100.0, 100.0, 100.5])
    monkeypatch.setattr(resources.time, "monotonic", lambda: next(clock))
    ScriptedPopen.script = [0]
    assert run_limited_python(PROBE, root, _limits(wall=1)) is None


def test_success_after_the_deadline_does_not_cancel_the_timeout(tmp_path, scripted):
    root = _root(tmp_path, "ok")
    ScriptedPopen.script = [subprocess.TimeoutExpired("x", 1), 0]
    _error("ISOLATED_WALL_TIMEOUT", lambda: run_limited_python(PROBE, root, _limits(wall=1)))
    proc, = ScriptedPopen.instances
    timeouts = [timeout for timeout, _ in proc.waits]
    assert 0 < timeouts[0] <= 1 and timeouts[1:] == [None]
    assert proc.returncode == 0
    assert scripted == [(999999, signal.SIGKILL)]


def test_second_interruption_while_reaping_keeps_the_first(tmp_path, scripted):
    root = _root(tmp_path, "ok")
    first, second = KeyboardInterrupt(), KeyboardInterrupt()
    ScriptedPopen.script = [first, second, -signal.SIGKILL]
    with pytest.raises(KeyboardInterrupt) as caught:
        run_limited_python(PROBE, root, _limits(wall=1))
    assert caught.value is first
    proc, = ScriptedPopen.instances
    timeouts = [timeout for timeout, _ in proc.waits]
    assert 0 < timeouts[0] <= 1 and timeouts[1:] == [None, None]
    assert proc.returncode == -signal.SIGKILL
    assert scripted == [(999999, signal.SIGKILL)]
