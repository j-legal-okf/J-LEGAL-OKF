"""Test-only worker for the resource-limit tests. Not a public API.

Run by ``_resource_bootstrap``; ``sys.argv[1]`` is the root directory
(``sys.argv[0]`` is changed by ``runpy`` while the module runs). Reads
``root/probe.json`` (``{"mode": ...}``) and behaves as the mode says. Waits
are bounded so that a broken deadline cannot hang a test run for long.
"""

import json
import os
import resource
import signal
import subprocess
import sys
import time

_SLEEP_SECONDS = 30
_FIXED_ENV = {"LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TZ": "UTC", "PATH": "/usr/bin:/bin"}


def _spin():
    while True:
        pass


def main():
    root = sys.argv[1]
    with open(os.path.join(root, "probe.json"), encoding="utf-8") as handle:
        mode = json.load(handle)["mode"]

    if mode == "ok":
        with open(os.path.join(root, "done"), "wb") as handle:
            handle.write(b"done")
    elif mode == "report":
        report = {
            "cpu": list(resource.getrlimit(resource.RLIMIT_CPU)),
            "as": list(resource.getrlimit(resource.RLIMIT_AS)),
            "core": list(resource.getrlimit(resource.RLIMIT_CORE)),
            "env_names": sorted(os.environ),
            "tmpdir_is_root": os.environ.get("TMPDIR") == root,
            "fixed_values_match": all(os.environ.get(k) == v for k, v in _FIXED_ENV.items()),
            "isolated": sys.flags.isolated,
            "dont_write_bytecode": sys.flags.dont_write_bytecode,
            "new_session": os.getsid(0) == os.getpid(),
            "cwd_is_root": os.getcwd() == root,
        }
        with open(os.path.join(root, "report.json"), "w", encoding="utf-8") as handle:
            json.dump(report, handle)
    elif mode == "spin":
        _spin()
    elif mode == "ignore_xcpu":
        signal.signal(signal.SIGXCPU, signal.SIG_IGN)
        _spin()
    elif mode == "alloc":
        held = []
        for _ in range(32):  # at most 512 MiB, then report that no limit applied
            held.append(bytearray(16 * 1024 * 1024))
        sys.exit(9)
    elif mode == "sleep":
        time.sleep(_SLEEP_SECONDS)
    elif mode == "spawn_sleep":
        child = subprocess.Popen(
            [sys.executable, "-c", f"import time; time.sleep({_SLEEP_SECONDS})"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        # Publish the complete pid atomically: readers never see a partial file.
        partial = os.path.join(root, "grandchild.pid.partial")
        # pid and start time (field 22 of /proc/<pid>/stat) identify the
        # process even if the pid number is later reused.
        with open(f"/proc/{child.pid}/stat", encoding="ascii") as stat_file:
            start_time = stat_file.read().rsplit(")", 1)[1].split()[19]
        with open(partial, "w", encoding="ascii") as handle:
            handle.write(f"{child.pid} {start_time}")
        os.replace(partial, os.path.join(root, "grandchild.pid"))
        time.sleep(_SLEEP_SECONDS)
    elif mode == "raise":
        raise RuntimeError("probe")
    elif mode == "exit3":
        sys.exit(3)
    elif mode == "exit71":
        sys.exit(71)
    elif mode == "exit_str":
        sys.exit("probe-text")
    elif mode == "exit_false":
        sys.exit(False)
    elif mode == "exit_float":
        sys.exit(0.0)
    elif mode == "exit_intenum":
        import enum
        sys.exit(enum.IntEnum("Code", "THREE", start=3).THREE)
    elif mode == "exit_zero":
        sys.exit(0)
    elif mode == "exit_none":
        sys.exit(None)
    else:
        sys.exit(2)


if __name__ == "__main__":
    main()
