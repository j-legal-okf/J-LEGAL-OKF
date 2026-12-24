"""No historical third-party process can grant acceptance to a new bundle."""
import json
import subprocess

import pytest

from jlegal_okf.assurance.__main__ import main
from jlegal_okf.assurance.contracts import AssuranceError
from jlegal_okf.assurance.external import external


@pytest.mark.parametrize("lock", ["historical", "forged", "missing"])
def test_external_unavailable(tmp_path, monkeypatch, lock):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    original = b'---\nokf_version: "0.3"\n---\n# Example\n'
    (bundle / "index.md").write_bytes(original)
    path = tmp_path / "lock.json"
    if lock != "missing":
        path.write_text(json.dumps({"revision": lock}))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("unexpected tool"))
    target = tmp_path / "report"
    assert main(["external", "--bundle", str(bundle), "--tool-lock", str(path),
                 "--tool-root", str(tmp_path), "--out-dir", str(target)]) == 1
    report = json.loads((target / "external.json").read_bytes())
    assert report["state"] == "not_checked" and report["passed"] is False
    assert report["official_compliance"] == "not-established" and report["judgment"] is None
    assert (bundle / "index.md").read_bytes() == original


def test_external_rejects_report_inside_bundle(tmp_path):
    with pytest.raises(AssuranceError, match="OUTPUT_WITHIN_BUNDLE"):
        external(tmp_path, tmp_path, tmp_path, tmp_path / "report")
