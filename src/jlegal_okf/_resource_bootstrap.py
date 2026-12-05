"""Child entry point for ``resources.run_limited_python``.

Started as ``python -I -B <this file> <cpu> <as> <module> <root>``. It sets
the child's limits before importing the package or the worker module, then
runs the worker. Interpreter start-up (``site`` and the modules it loads)
happens before this file runs and is outside the limits. This file itself
prints nothing; the worker writes to the process's own standard streams,
which ``run_limited_python`` sets to DEVNULL.

Exit codes: 0 success, 1-69 the worker's own failure, 70 invalid arguments or
limit setup failed (including an interruption during setup), 71 MemoryError
after the limits were set, 72 any other unexpected failure (including worker
exit values that are not an exact int in 0-69).

``cpu`` and ``as`` must be canonical ASCII decimals: no sign, no leading zero,
at most 19 digits, value 1..2**62.
"""

import sys

try:
    import resource
    import signal
except BaseException:
    if __name__ == "__main__":
        sys.exit(70)
    raise

_MAX_LIMIT = 2**62
_EXIT_SETUP = 70
_EXIT_MEMORY = 71
_EXIT_UNEXPECTED = 72


def _limit(text):
    # Check the spelling before int(): long inputs would hit the
    # int/str conversion digit limit and raise.
    if (type(text) is not str or not 1 <= len(text) <= 19 or not text.isascii()
            or not text.isdigit() or text[0] == "0"):
        return None
    value = int(text)
    if not 1 <= value <= _MAX_LIMIT:
        return None
    return value


def _apply_limits(cpu, address_space):
    """Restore default SIGXCPU handling, then set the hard limits."""
    signal.signal(signal.SIGXCPU, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGXCPU})
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (address_space, address_space))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))


def _worker_exit(code):
    if code is None:
        return 0
    # bool is a subclass of int, and 0.0 == 0: check the exact type first.
    if type(code) is int and 0 <= code <= 69:
        return code
    return _EXIT_UNEXPECTED


def main(argv):
    try:
        if len(argv) != 4:
            return _EXIT_SETUP
        cpu, address_space = _limit(argv[0]), _limit(argv[1])
        module, root = argv[2], argv[3]
        if cpu is None or address_space is None or type(root) is not str or not root.startswith("/"):
            return _EXIT_SETUP
        _apply_limits(cpu, address_space)
    except BaseException:
        return _EXIT_SETUP

    # Limits are in force from here on. Preparation and the worker are kept
    # apart: only the worker's own SystemExit carries its exit value.
    try:
        import re
        if type(module) is not str or not re.fullmatch(r"jlegal_okf(\.[a-z_][a-z0-9_]*)+", module):
            return _EXIT_SETUP
        from pathlib import Path
        import runpy
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        sys.argv = [module, root]
    except MemoryError:
        return _EXIT_MEMORY
    except BaseException:
        return _EXIT_UNEXPECTED
    try:
        runpy.run_module(module, run_name="__main__", alter_sys=True)
    except SystemExit as stop:
        return _worker_exit(stop.code)
    except MemoryError:
        return _EXIT_MEMORY
    except BaseException:
        return _EXIT_UNEXPECTED
    return 0


def _entry():
    try:
        code = main(sys.argv[1:])
    except BaseException:
        code = _EXIT_UNEXPECTED
    sys.exit(code)


if __name__ == "__main__":
    _entry()
