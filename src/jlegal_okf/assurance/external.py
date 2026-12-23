"""Report the unavailable external judgment without executing a v0.2 tool."""
from __future__ import annotations

import math
from pathlib import Path

from .contracts import AssuranceError, new_output, reject_symlinks, write_json


def external(tool_root: Path, tool_lock: Path, bundle: Path, out_dir: Path,
             timeout_seconds: float = 120) -> dict:
    """Keep the CLI interface until an independent v0.3 tool has been reviewed."""
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise AssuranceError("TIMEOUT_POSITIVE_REQUIRED")
    reject_symlinks(bundle)
    reject_symlinks(out_dir)
    if out_dir.resolve().is_relative_to(bundle.resolve()):
        raise AssuranceError("OUTPUT_WITHIN_BUNDLE")
    new_output(out_dir)
    report = {"schema": "jlegal-external-result/v2", "okf_version": "0.3",
              "official_compliance": "not-established", "state": "not_checked",
              "code": "NO_REVIEWED_OKF_03_TOOL", "judgment": None, "passed": False}
    write_json(out_dir / "external.json", report)
    return report
