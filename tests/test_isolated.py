"""Isolated conversion contracts using synthetic sources and bounded probes."""

import copy
import json
import os
from pathlib import Path
import shutil
import stat
import sys

import pytest

if sys.platform != "linux":
    pytest.skip("Linux resource-limit contract", allow_module_level=True)

from jlegal_okf import _isolated_worker as worker
from jlegal_okf import isolated, legal_okf, pipeline, publication, resources
from jlegal_okf.adapters import default_registry
from jlegal_okf.errors import JLegalError
from jlegal_okf.relations_index import RULESET, RULESET_PROVISIONAL
from jlegal_okf.resources import ResourceLimits


SOURCE = Path(__file__).parents[1] / "examples" / "synthetic_egov_law.xml"
MATRIX = SOURCE.parent / "fixtures" / "synthetic_egov_structure_matrix.xml"
STAMP = "2024-01-01T00:00:00Z"
RIGHTS = {"source_license": "Public Data License 1.0", "bundle_license": "Apache-2.0",
          "redistribution_allowed": True, "commercial_use_allowed": None}


def _limits(wall=20):
    return ResourceLimits(cpu_seconds=5, wall_seconds=wall, address_space_bytes=512 * 1024 * 1024)


def _error(tmp_path, code, action):
    with pytest.raises(JLegalError) as caught:
        action()
    exc = caught.value
    assert str(exc) == code
    assert str(tmp_path) not in str(exc)
    assert exc.__cause__ is None
    assert exc.__suppress_context__ is True or exc.__context__ is None
    return exc


@pytest.fixture
def json_source(tmp_path):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({
        "jurisdiction": "Example", "authority": "Test", "source_law_key": "invented",
        "nodes": [{"locator": "root", "kind": "law", "text": "Invented law", "children": [
            {"locator": "article", "kind": "article", "ordinal": 1, "text": "Invented provision"},
        ]}],
    }), encoding="utf-8")
    return source


def _bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def _no_root(destination, *, absent=True):
    if absent:
        assert not os.path.lexists(destination)
    assert list(destination.parent.glob(destination.name + ".isolated.*")) == []


def _compile(destination, **kwargs):
    arguments = {"input_path": "source.json", "adapter": None, "corpus_id": "invented"}
    arguments.update(kwargs)
    return isolated.compile_isolated(out_dir=destination, **arguments)


def _success(operation="compile"):
    data = {"nodes": 2}
    if operation == "export":
        data.update(corpus_sha256="a" * 64, profile=legal_okf.PROFILE,
                    relations={"ruleset": RULESET, "ruleset_provisional": RULESET_PROVISIONAL,
                               "definitions": 1, "resolved": 2,
                               "external": 3, "unresolved": 4})
    return {"schema": "jlegal-isolated-result/v1", "operation": operation, "status": "ok", "data": data}


def _failure(code="ISOLATED_INPUT_REFUSED", operation="compile"):
    return {"schema": "jlegal-isolated-result/v1", "operation": operation, "status": "error", "code": code}


def _fake_product(root, result=None):
    root = Path(root)
    (root / "product").mkdir()
    (root / "product" / "payload").write_bytes(b"synthetic product")
    if result is None:
        operation = json.loads((root / "request.json").read_bytes())["operation"]
        result = _success(operation)
    (root / "result.json").write_bytes(json.dumps(result).encode("utf-8"))


@pytest.fixture
def fake_run(monkeypatch):
    calls = []

    def run(module, root, limits):
        calls.append((module, Path(root), limits))
        _fake_product(root)

    monkeypatch.setattr(isolated.resources, "run_limited_python", run)
    return calls


def _no_parent_conversion(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("conversion ran in parent")

    monkeypatch.setattr(pipeline, "compile_corpus", forbidden)
    monkeypatch.setattr(legal_okf, "export_okf", forbidden)


# Parent and real-process contracts.


@pytest.mark.parametrize("case", ["json", "auto", "egov", "xml_mapping", "rights", "acquisition", "path_id", "long_id"])
def test_real_compile_matches_ordinary_bytes(tmp_path, json_source, monkeypatch, case):
    source = json_source
    arguments = {"adapter": "json", "corpus_id": "invented"}
    if case == "auto":
        arguments["adapter"] = None
    elif case in {"egov", "rights", "acquisition"}:
        source = SOURCE if case == "egov" else MATRIX
        arguments.update(adapter="egov_xml", converted_at=STAMP)
        if case != "egov":
            arguments["mapping"] = {"law_id": "SyntheticStructureMatrix001"}
        if case == "rights":
            arguments["rights"] = RIGHTS
        elif case == "acquisition":
            acquisition = dict(default_registry().adapt(
                source, name="egov_xml", mapping=arguments["mapping"]).source_metadata)
            acquisition.update(
                requested_law_id="SyntheticStructureMatrix001",
                source_url="https://laws.e-gov.go.jp/api/2/law_data/SyntheticStructureMatrix001?law_full_text_format=xml&response_format=xml",
                retrieved_at="2026-01-02T03:04:05Z",
            )
            arguments["acquisition"] = acquisition
    elif case == "xml_mapping":
        source = tmp_path / "source.xml"
        source.write_text("<r><x><j>Example</j><a>Act</a><s>source</s><l>root</l>"
                          "<k>law</k><d>0</d><t>Invented</t></x></r>", encoding="utf-8")
        mapping = {"row": "x", "fields": {
            "jurisdiction": "j", "authority": "a", "source_law_key": "s", "locator": "l",
            "kind": "k", "depth": {"path": "d", "type": "int"}, "text": "t",
        }}
        mapping_path = tmp_path / "mapping.json"
        mapping_path.write_text(json.dumps(mapping), encoding="utf-8")
        arguments.update(adapter="xml", mapping=mapping, mapping_path=mapping_path)
    elif case == "path_id":
        arguments["corpus_id"] = str(tmp_path)
    elif case == "long_id":
        arguments["corpus_id"] = "x" * 70000
    ordinary = pipeline.compile_corpus(source, out_dir=tmp_path / "ordinary", **arguments)
    _no_parent_conversion(monkeypatch)
    destination = tmp_path / "isolated"
    result = isolated.compile_isolated(source, out_dir=destination, limits=_limits(), **arguments)
    assert _bytes(destination) == _bytes(tmp_path / "ordinary")
    assert set(result) == set(ordinary)
    assert result["nodes"] == ordinary["nodes"]
    assert result["corpus_id"] == ordinary["corpus_id"] == arguments["corpus_id"]
    assert result["out_dir"] == str(destination)
    for key, name in {"corpus": "corpus.jsonl", "crosswalk": "crosswalk.jsonl",
                      "projection": "projection.jsonl", "manifest": "manifest.json"}.items():
        assert result[key] == str(destination / name)
    if case == "acquisition":
        manifest = json.loads((destination / "manifest.json").read_bytes())
        assert manifest["acquisition"]["retrieved_at"] == arguments["acquisition"]["retrieved_at"]
    _no_root(destination, absent=False)


def test_real_export_matches_ordinary_bytes(tmp_path, monkeypatch):
    canonical = pipeline.compile_corpus(SOURCE, adapter="egov_xml", out_dir=tmp_path / "canonical",
                                        corpus_id="invented", converted_at=STAMP)
    ordinary = legal_okf.export_okf(canonical["corpus"], canonical["manifest"], tmp_path / "ordinary", source=SOURCE)
    _no_parent_conversion(monkeypatch)
    destination = tmp_path / "isolated"
    result = isolated.export_isolated(canonical["corpus"], canonical["manifest"], destination,
                                     source=SOURCE, limits=_limits())
    assert _bytes(destination) == _bytes(tmp_path / "ordinary")
    assert set(result) == set(ordinary)
    for key in ("nodes", "corpus_sha256", "profile", "relations"):
        assert result[key] == ordinary[key]
    assert result["bundle"] == str(destination)
    _no_root(destination, absent=False)


@pytest.mark.parametrize("case", ["missing", "broken", "timeout"])
def test_real_failure_cleans_private_root(tmp_path, monkeypatch, case):
    source = tmp_path / "source.json"
    if case != "missing":
        source.write_bytes(b"{broken")
    _no_parent_conversion(monkeypatch)
    destination = tmp_path / "new" / "out"
    code = "ISOLATED_WALL_TIMEOUT" if case == "timeout" else "ISOLATED_INPUT_REFUSED"
    _error(tmp_path, code, lambda: _compile(destination, input_path=source, adapter="json",
                                           limits=_limits(0.001 if case == "timeout" else 20)))
    _no_root(destination)


@pytest.mark.parametrize("kind", ["empty", "nonempty", "file", "dangling"])
def test_existing_destination_is_untouched(tmp_path, fake_run, kind):
    destination = tmp_path / "out"
    if kind in {"empty", "nonempty"}:
        destination.mkdir()
        if kind == "nonempty":
            (destination / "keep").write_bytes(b"keep")
    elif kind == "file":
        destination.write_bytes(b"keep")
    else:
        destination.symlink_to(tmp_path / "missing")
    inode = destination.lstat().st_ino
    _error(tmp_path, "PUBLICATION_DESTINATION_EXISTS", lambda: _compile(destination))
    assert fake_run == []
    assert destination.lstat().st_ino == inode
    if kind == "empty":
        assert list(destination.iterdir()) == []
    elif kind == "nonempty":
        assert _bytes(destination) == {"keep": b"keep"}
    elif kind == "file":
        assert destination.read_bytes() == b"keep"
    else:
        assert destination.is_symlink() and os.readlink(destination) == str(tmp_path / "missing")
    _no_root(destination, absent=False)


class LimitsSubclass(ResourceLimits):
    pass


@pytest.mark.parametrize("limits", [0, {}, "limits", LimitsSubclass()])
def test_limits_rejected_before_any_files(tmp_path, fake_run, limits):
    _error(tmp_path, "ISOLATED_LIMITS_INVALID", lambda: _compile(tmp_path / "new" / "out", limits=limits))
    assert fake_run == [] and list(tmp_path.iterdir()) == []


def test_unsupported_precedes_arguments_and_files(tmp_path, fake_run, monkeypatch):
    monkeypatch.setattr(resources.sys, "platform", "other")
    _error(tmp_path, "ISOLATED_UNSUPPORTED", lambda: _compile(tmp_path / "new" / "out", input_path=42))
    assert fake_run == [] and list(tmp_path.iterdir()) == []


class StringSubclass(str):
    pass


class BadPath:
    def __init__(self, exception):
        self.exception = exception

    def __fspath__(self):
        raise self.exception


class ValuePath:
    def __init__(self, value):
        self.value = value

    def __fspath__(self):
        return self.value


@pytest.mark.parametrize("kind", ["int", "bytes", "runtime", "diagnostic", "empty", "root", "dot", "dotdot", "nul", "parent_file", "parent_loop"])
def test_invalid_output_paths(tmp_path, fake_run, kind):
    destination = tmp_path / "out"
    if kind == "int":
        value = 42
    elif kind == "bytes":
        value = bytes(destination)
    elif kind in {"runtime", "diagnostic"}:
        cls = RuntimeError if kind == "runtime" else JLegalError
        value = BadPath(cls("private: " + str(tmp_path)))
    elif kind in {"empty", "root"}:
        value = "" if kind == "empty" else "/"
    elif kind in {"dot", "dotdot", "nul"}:
        value = str(destination) + {"dot": "/./", "dotdot": "/../", "nul": "\x00"}[kind]
    else:
        parent = tmp_path / "parent"
        if kind == "parent_file":
            parent.write_bytes(b"keep")
        else:
            parent.symlink_to(parent)
        value = parent / "out"
    _error(tmp_path, "PUBLICATION_PATH_INVALID", lambda: _compile(value))
    assert fake_run == []
    assert list(tmp_path.glob("*.isolated.*")) == []


@pytest.mark.parametrize("name,value", [
    ("input_path", None), ("input_path", 42), ("input_path", b"source"),
    ("input_path", StringSubclass("source")), ("input_path", ValuePath(StringSubclass("source"))),
    ("input_path", ValuePath(b"source")), ("input_path", "a\x00b"),
    ("mapping_path", b"mapping"), ("mapping_path", StringSubclass("mapping")),
    ("corpus_id", None), ("corpus_id", 42), ("corpus_id", StringSubclass("id")),
    ("adapter", 42), ("adapter", StringSubclass("json")),
    ("converted_at", 42), ("converted_at", StringSubclass(STAMP)),
])
def test_invalid_compile_argument_types(tmp_path, fake_run, name, value):
    _error(tmp_path, "ISOLATED_INPUT_REFUSED", lambda: _compile(tmp_path / "new" / "out", **{name: value}))
    assert fake_run == [] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("name", ["corpus", "manifest", "source"])
@pytest.mark.parametrize("value", [42, b"source", StringSubclass("source"), "a\x00b"])
def test_invalid_export_argument_types(tmp_path, fake_run, name, value):
    args = {"corpus": "corpus", "manifest": "manifest", "source": None}
    args[name] = value
    _error(tmp_path, "ISOLATED_INPUT_REFUSED", lambda: isolated.export_isolated(**args, out_dir=tmp_path / "new" / "out"))
    assert fake_run == [] and list(tmp_path.iterdir()) == []


def test_input_fspath_error_is_private(tmp_path, fake_run):
    _error(tmp_path, "ISOLATED_INPUT_REFUSED", lambda: _compile(
        tmp_path / "new" / "out", input_path=BadPath(JLegalError(str(tmp_path)))))
    assert fake_run == [] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("option", ["mapping", "acquisition", "rights"])
def test_invalid_options_preserve_fixed_code_and_hide_outer_context(tmp_path, fake_run, option):
    try:
        raise RuntimeError("private: " + str(tmp_path))
    except RuntimeError:
        _error(tmp_path, "INPUT_OPTION_BYTES_LIMIT", lambda: _compile(
            tmp_path / "new" / "out", **{option: {"x": "a" * (1024 * 1024 + 1)}}))
    assert fake_run == [] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("mask", [0o022, 0o077])
@pytest.mark.parametrize("operation", ["compile", "export"])
def test_request_canonical_bytes_modes_and_defaults(tmp_path, monkeypatch, mask, operation):
    calls = []
    open_calls = []
    mkdir_calls = []
    real_open, real_mkdir = os.open, os.mkdir

    def record_open(path, flags, mode=0o777, **kwargs):
        if Path(path).name == "request.json":
            open_calls.append((flags, mode))
        return real_open(path, flags, mode, **kwargs)

    def record_mkdir(path, mode=0o777, **kwargs):
        if ".isolated." in Path(path).name:
            mkdir_calls.append(mode)
        return real_mkdir(path, mode, **kwargs)

    monkeypatch.setattr(os, "open", record_open)
    monkeypatch.setattr(os, "mkdir", record_mkdir)
    if operation == "compile":
        expected_arguments = {"input_path": os.path.join(os.getcwd(), "入力.json"), "adapter": None,
                              "corpus_id": "架空", "mapping": None, "mapping_path": None,
                              "acquisition": None, "converted_at": None, "rights": None}
    else:
        expected_arguments = {"corpus": os.path.join(os.getcwd(), "本文.jsonl"),
                              "manifest": os.path.join(os.getcwd(), "manifest.json"), "source": None}
    expected = {"schema": "jlegal-isolated-request/v1", "operation": operation, "arguments": expected_arguments}

    def run(module, root, limits):
        root = Path(root)
        calls.append(limits)
        assert module == "jlegal_okf._isolated_worker"
        assert stat.S_IMODE(root.stat().st_mode) == 0o700
        assert stat.S_IMODE((root / "request.json").stat().st_mode) == 0o600
        assert (root / "request.json").read_bytes() == json.dumps(
            expected, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        _fake_product(root)

    monkeypatch.setattr(resources, "run_limited_python", run)
    previous = os.umask(mask)
    try:
        if operation == "compile":
            _compile(tmp_path / "out", input_path="入力.json", corpus_id="架空")
        else:
            isolated.export_isolated("本文.jsonl", "manifest.json", tmp_path / "out")
    finally:
        os.umask(previous)
    assert calls == [ResourceLimits()]
    assert mkdir_calls == [0o700]
    assert open_calls == [(os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)]


@pytest.mark.parametrize("operation", ["compile", "export"])
def test_all_request_arguments_and_explicit_limits(tmp_path, monkeypatch, operation):
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "other" / "directory"
    target.mkdir(parents=True)
    (tmp_path / "alias").symlink_to(target, target_is_directory=True)
    limits = ResourceLimits(cpu_seconds=7, wall_seconds=11.5, address_space_bytes=300 * 1024 * 1024)
    if operation == "compile":
        arguments = {"input_path": "alias/../source.json", "adapter": "json", "corpus_id": "invented",
                     "mapping": {"x": "y"}, "mapping_path": "mapping.json", "rights": RIGHTS,
                     "acquisition": {"retrieved_at": "2026-01-02T03:04:05Z"}, "converted_at": STAMP}
        paths = ("input_path", "mapping_path")
    else:
        arguments = {"corpus": "corpus.jsonl", "manifest": "manifest.json", "source": "source.xml"}
        paths = ("corpus", "manifest", "source")
    expected = dict(arguments)
    for key in paths:
        expected[key] = os.path.join(os.getcwd(), expected[key])
    calls = []

    def run(module, root, actual_limits):
        request = json.loads((Path(root) / "request.json").read_bytes())
        assert request == {"schema": "jlegal-isolated-request/v1", "operation": operation, "arguments": expected}
        assert actual_limits == limits
        calls.append(actual_limits)
        _fake_product(root)

    monkeypatch.setattr(resources, "run_limited_python", run)
    if operation == "compile":
        isolated.compile_isolated(**arguments, out_dir=tmp_path / "out", limits=limits)
    else:
        isolated.export_isolated(**arguments, out_dir=tmp_path / "out", limits=limits)
    assert len(calls) == 1


def test_encoded_request_limit_includes_utf8_and_json_overhead(tmp_path, monkeypatch, fake_run):
    arguments = {"input_path": str(tmp_path / "入力.json"), "adapter": None, "corpus_id": "架空",
                 "mapping": None, "mapping_path": None, "acquisition": None, "converted_at": None, "rights": None}
    request = {"schema": "jlegal-isolated-request/v1", "operation": "compile", "arguments": arguments}
    size = len(json.dumps(request, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode("utf-8"))
    assert sum(len(value) for value in arguments.values() if type(value) is str) <= size - 1
    monkeypatch.setattr(isolated, "REQUEST_MAX_BYTES", size)
    isolated.compile_isolated(**arguments, out_dir=tmp_path / "exact")
    assert len(fake_run) == 1
    monkeypatch.setattr(isolated, "REQUEST_MAX_BYTES", size - 1)
    _error(tmp_path, "ISOLATED_PROTOCOL_INVALID", lambda: isolated.compile_isolated(**arguments, out_dir=tmp_path / "over"))
    assert len(fake_run) == 1
    _no_root(tmp_path / "over")


def test_character_limit_precedes_encoding_and_destination(tmp_path, monkeypatch, fake_run):
    calls = []
    monkeypatch.setattr(isolated, "REQUEST_MAX_BYTES", 20)
    monkeypatch.setattr(isolated, "_encode_json", lambda value: calls.append(value))
    _error(tmp_path, "ISOLATED_PROTOCOL_INVALID", lambda: _compile(tmp_path / "new" / "out", corpus_id="x" * 21))
    assert calls == [] and fake_run == [] and list(tmp_path.iterdir()) == []


def test_parent_surrogate_is_encoding_refusal(tmp_path, fake_run):
    _error(tmp_path, "ISOLATED_INPUT_REFUSED", lambda: _compile(tmp_path / "out", corpus_id="\ud800"))
    assert fake_run == []
    _no_root(tmp_path / "out")


@pytest.mark.parametrize("where", ["root", "request"])
def test_staging_errors_hide_paths_and_clean(tmp_path, monkeypatch, fake_run, where):
    def denied(*args, **kwargs):
        raise OSError("private: " + str(tmp_path))

    if where == "root":
        monkeypatch.setattr(isolated.tempfile, "mkdtemp", denied)
    else:
        monkeypatch.setattr(isolated, "_write_exclusive", denied)
    _error(tmp_path, "ISOLATED_STAGING_FAILED", lambda: _compile(tmp_path / "out"))
    assert fake_run == []
    _no_root(tmp_path / "out")


@pytest.mark.parametrize("kind", [
    "missing", "symlink", "directory", "oversize", "utf8", "duplicate", "unknown_key", "missing_key",
    "schema", "operation", "status", "nan", "infinity", "negative_infinity", "depth",
    "bool", "negative", "overflow", "sha_upper", "sha_short", "profile", "unknown_code", "corpus_id",
    "error_schema", "error_operation", "scalar", "integer_digits", "float_overflow",
])
def test_invalid_results_never_publish(tmp_path, monkeypatch, kind):
    operation = "export" if kind in {"sha_upper", "sha_short", "profile"} else "compile"
    document = _success(operation)
    if kind in {"schema", "operation", "status"}:
        document[kind] = "unknown"
    elif kind == "unknown_key":
        document["extra"] = 0
    elif kind == "missing_key":
        del document["data"]
    elif kind in {"bool", "negative", "overflow"}:
        document["data"]["nodes"] = {"bool": True, "negative": -1, "overflow": 2**63}[kind]
    elif kind in {"sha_upper", "sha_short"}:
        document["data"]["corpus_sha256"] = "A" * 64 if kind == "sha_upper" else "a" * 63
    elif kind == "profile":
        document["data"]["profile"] = "unknown"
    elif kind == "corpus_id":
        document["data"]["corpus_id"] = "invented"
    elif kind == "unknown_code":
        document = _failure("UNKNOWN")
    elif kind in {"error_schema", "error_operation"}:
        document = _failure()
        document[kind.removeprefix("error_")] = "unknown"
    raw = json.dumps(document).encode("utf-8")
    if kind == "oversize":
        raw += b" " * (65537 - len(raw))
    elif kind == "utf8":
        raw = b"\xff"
    elif kind == "duplicate":
        raw = raw.replace(b'"nodes": 2', b'"nodes": 2,"nodes": 2')
    elif kind in {"nan", "infinity", "negative_infinity", "integer_digits", "float_overflow"}:
        number = {"nan": b"NaN", "infinity": b"Infinity", "negative_infinity": b"-Infinity",
                  "integer_digits": b"1" * 1301, "float_overflow": b"1e400"}[kind]
        raw = raw.replace(b'"nodes": 2', b'"nodes": ' + number)
    elif kind == "depth":
        raw = raw.replace(b'"nodes": 2', b'"nodes": [[[0]]]')
    elif kind == "scalar":
        raw = b"null"
    publications = []
    roots = []
    outside = tmp_path / "outside"
    outside.write_bytes(raw)

    def run(module, root, limits):
        root = Path(root)
        roots.append(root)
        _fake_product(root, document)
        path = root / "result.json"
        path.unlink()
        if kind == "missing":
            return
        if kind == "symlink":
            path.symlink_to(outside)
        elif kind == "directory":
            path.mkdir()
        else:
            path.write_bytes(raw)

    monkeypatch.setattr(resources, "run_limited_python", run)
    monkeypatch.setattr(isolated, "publish_directory_noreplace", lambda *args: publications.append(args))
    destination = tmp_path / "out"
    action = (lambda: _compile(destination)) if operation == "compile" else (
        lambda: isolated.export_isolated("corpus", "manifest", destination))
    _error(tmp_path, "ISOLATED_PROTOCOL_INVALID", action)
    assert publications == [] and len(roots) == 1 and not roots[0].exists()
    assert outside.read_bytes() == raw
    _no_root(destination)


@pytest.mark.parametrize("field", ["definitions", "resolved", "external", "unresolved"])
@pytest.mark.parametrize("value", [True, False, -1, 2**63, 1.0, "1", None, [], {}])
def test_invalid_relation_counts_never_publish(tmp_path, monkeypatch, field, value):
    document = _success("export")
    document["data"]["relations"][field] = value
    publications = []
    monkeypatch.setattr(resources, "run_limited_python",
                        lambda module, root, limits: _fake_product(root, document))
    monkeypatch.setattr(isolated, "publish_directory_noreplace", lambda *args: publications.append(args))
    destination = tmp_path / "out"
    _error(tmp_path, "ISOLATED_PROTOCOL_INVALID",
           lambda: isolated.export_isolated("corpus", "manifest", destination))
    assert publications == []
    _no_root(destination)


@pytest.mark.parametrize("kind", [
    "missing-relations", "extra-data", "null", "array", "missing-ruleset", "wrong-ruleset",
    "missing-ruleset_provisional", "non-bool-provisional", "wrong-provisional",
    "missing-definitions", "missing-resolved", "missing-external", "missing-unresolved", "extra-key",
])
def test_invalid_relations_shape_never_publishes(tmp_path, monkeypatch, kind):
    document = _success("export")
    relations = document["data"]["relations"]
    if kind == "missing-relations":
        del document["data"]["relations"]
    elif kind == "extra-data":
        document["data"]["extra"] = 0
    elif kind in {"null", "array"}:
        document["data"]["relations"] = None if kind == "null" else []
    elif kind.startswith("missing-"):
        del relations[kind.removeprefix("missing-")]
    elif kind == "wrong-ruleset":
        relations["ruleset"] = "unknown"
    elif kind == "non-bool-provisional":
        relations["ruleset_provisional"] = int(RULESET_PROVISIONAL)
    elif kind == "wrong-provisional":
        relations["ruleset_provisional"] = not RULESET_PROVISIONAL
    else:
        relations["extra"] = 0
    publications = []
    monkeypatch.setattr(resources, "run_limited_python",
                        lambda module, root, limits: _fake_product(root, document))
    monkeypatch.setattr(isolated, "publish_directory_noreplace", lambda *args: publications.append(args))
    destination = tmp_path / "out"
    _error(tmp_path, "ISOLATED_PROTOCOL_INVALID",
           lambda: isolated.export_isolated("corpus", "manifest", destination))
    assert publications == []
    _no_root(destination)


@pytest.mark.parametrize("count", [0, 2**63 - 1])
def test_relation_count_bounds_are_preserved(tmp_path, monkeypatch, count):
    document = _success("export")
    document["data"]["relations"].update({key: count for key in
                                         ("definitions", "resolved", "external", "unresolved")})
    monkeypatch.setattr(resources, "run_limited_python",
                        lambda module, root, limits: _fake_product(root, document))
    destination = tmp_path / "out"
    result = isolated.export_isolated("corpus", "manifest", destination)
    assert result == {"bundle": str(destination), **document["data"]}
    assert (destination / "payload").read_bytes() == b"synthetic product"
    _no_root(destination, absent=False)


@pytest.mark.parametrize("code", ["ISOLATED_INPUT_REFUSED", "ISOLATED_MEMORY_LIMIT", "ISOLATED_WORKER_FAILED"])
def test_worker_error_result_never_publishes(tmp_path, monkeypatch, code):
    publications = []
    monkeypatch.setattr(resources, "run_limited_python", lambda module, root, limits: _fake_product(root, _failure(code)))
    monkeypatch.setattr(isolated, "publish_directory_noreplace", lambda *args: publications.append(args))
    _error(tmp_path, code, lambda: _compile(tmp_path / "out"))
    assert publications == []
    _no_root(tmp_path / "out")


@pytest.mark.parametrize("nodes", [0, 2**63 - 1])
def test_exact_result_byte_limit_and_node_bounds_accepted(tmp_path, monkeypatch, nodes):
    def run(module, root, limits):
        document = _success()
        document["data"]["nodes"] = nodes
        _fake_product(root, document)
        path = Path(root) / "result.json"
        raw = path.read_bytes()
        path.write_bytes(raw + b" " * (65536 - len(raw)))

    monkeypatch.setattr(resources, "run_limited_python", run)
    result = _compile(tmp_path / "out")
    assert result["nodes"] == nodes
    assert _bytes(tmp_path / "out") == {"payload": b"synthetic product"}
    _no_root(tmp_path / "out", absent=False)


def test_parent_passes_bounded_numeric_hooks_to_decoder(tmp_path, monkeypatch, fake_run):
    real_loads = worker.json.loads
    hooks = []

    def loads(*args, **kwargs):
        if "parse_int" in kwargs:
            hooks.append(kwargs)
        return real_loads(*args, **kwargs)

    monkeypatch.setattr(worker.json, "loads", loads)
    _compile(tmp_path / "out")
    assert len(hooks) == 1
    with pytest.raises(ValueError):
        hooks[0]["parse_int"]("1" * 1301)
    with pytest.raises(ValueError):
        hooks[0]["parse_int"]("-" + "1" * 1301)
    with pytest.raises(ValueError):
        hooks[0]["parse_float"]("1e400")


@pytest.mark.parametrize("over", [False, True])
def test_result_short_reads_are_cumulatively_bounded(tmp_path, monkeypatch, over):
    raw = json.dumps(_success()).encode("utf-8")
    limit = len(raw)
    payload = raw + (b" " if over else b"")
    requests = []
    consumed = 0
    real_fdopen = worker.os.fdopen

    class ShortSource:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self, size):
            nonlocal consumed
            assert 0 < size <= limit + 1 - consumed
            requests.append(size)
            chunk = payload[consumed:consumed + min(size, 7)]
            consumed += len(chunk)
            assert consumed <= limit + 1
            return chunk

    def fdopen(fd, mode, *args, **kwargs):
        return ShortSource() if mode == "rb" else real_fdopen(fd, mode, *args, **kwargs)

    monkeypatch.setattr(isolated, "RESULT_MAX_BYTES", limit)
    monkeypatch.setattr(worker.os, "fdopen", fdopen)
    monkeypatch.setattr(resources, "run_limited_python", lambda module, root, limits: _fake_product(root))
    if over:
        _error(tmp_path, "ISOLATED_PROTOCOL_INVALID", lambda: _compile(tmp_path / "out"))
        _no_root(tmp_path / "out")
    else:
        _compile(tmp_path / "out")
        _no_root(tmp_path / "out", absent=False)
    assert len(requests) > 1 and consumed == len(payload)


def test_result_fifo_rejected_without_read_or_blocking(tmp_path, monkeypatch):
    real_open, real_fdopen = os.open, os.fdopen
    fifo_fds = set()
    reads = []
    opens = []

    def open_checked(path, flags, *args, **kwargs):
        is_fifo = not isinstance(path, int) and Path(path).name == "result.json"
        if is_fifo:
            assert flags & os.O_NONBLOCK
            assert flags & os.O_NOFOLLOW
            opens.append(flags)
        fd = real_open(path, flags, *args, **kwargs)
        if is_fifo:
            fifo_fds.add(fd)
        return fd

    def fdopen_checked(fd, *args, **kwargs):
        if fd in fifo_fds:
            reads.append(fd)
            pytest.fail("FIFO must be refused before reading")
        return real_fdopen(fd, *args, **kwargs)

    def run(module, root, limits):
        os.mkfifo(Path(root) / "result.json")

    monkeypatch.setattr(resources, "run_limited_python", run)
    monkeypatch.setattr(os, "open", open_checked)
    monkeypatch.setattr(os, "fdopen", fdopen_checked)
    _error(tmp_path, "ISOLATED_PROTOCOL_INVALID", lambda: _compile(tmp_path / "out"))
    assert len(opens) == 1 and reads == []
    _no_root(tmp_path / "out")


@pytest.mark.parametrize("where", ["open", "read"])
def test_result_io_errors_are_protocol_errors(tmp_path, monkeypatch, fake_run, where):
    original = worker.os.open if where == "open" else worker.os.fdopen

    def broken(*args, **kwargs):
        if (where == "open" and Path(args[0]).name == "result.json") or (where == "read" and args[1] == "rb"):
            raise PermissionError("private: " + str(tmp_path))
        return original(*args, **kwargs)

    monkeypatch.setattr(worker.os, "open" if where == "open" else "fdopen", broken)
    _error(tmp_path, "ISOLATED_PROTOCOL_INVALID", lambda: _compile(tmp_path / "out"))
    _no_root(tmp_path / "out")


@pytest.mark.parametrize("kind", ["missing", "file", "symlink", "lstat_error"])
def test_product_must_be_directory_without_symlink(tmp_path, monkeypatch, kind):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_bytes(b"keep")
    original_lstat = os.lstat

    def run(module, root, limits):
        root = Path(root)
        (root / "result.json").write_text(json.dumps(_success()), encoding="utf-8")
        if kind == "file":
            (root / "product").write_bytes(b"file")
        elif kind == "symlink":
            (root / "product").symlink_to(outside, target_is_directory=True)
        elif kind == "lstat_error":
            (root / "product").mkdir()

    def lstat(path, *args, **kwargs):
        if kind == "lstat_error" and Path(path).name == "product":
            raise OSError("private: " + str(tmp_path))
        return original_lstat(path, *args, **kwargs)

    monkeypatch.setattr(resources, "run_limited_python", run)
    monkeypatch.setattr(os, "lstat", lstat)
    _error(tmp_path, "ISOLATED_PRODUCT_INVALID", lambda: _compile(tmp_path / "out"))
    assert _bytes(outside) == {"keep": b"keep"}
    _no_root(tmp_path / "out")


def test_publication_race_preserves_competing_inode(tmp_path, monkeypatch, fake_run):
    destination = tmp_path / "out"
    real_rename = publication._load_renameat2()
    inodes = []

    def compete(*args):
        destination.mkdir()
        inodes.append(destination.stat().st_ino)
        return real_rename(*args)

    monkeypatch.setattr(publication, "_load_renameat2", lambda: compete)
    _error(tmp_path, "PUBLICATION_DESTINATION_EXISTS", lambda: _compile(destination))
    assert inodes == [destination.stat().st_ino]
    assert list(destination.iterdir()) == []
    _no_root(destination, absent=False)


def test_unexpected_runner_exception_is_private(tmp_path, monkeypatch):
    def run(*args):
        raise RuntimeError("private: " + str(tmp_path))

    monkeypatch.setattr(resources, "run_limited_python", run)
    _error(tmp_path, "ISOLATED_CHILD_FAILED", lambda: _compile(tmp_path / "out"))
    _no_root(tmp_path / "out")


def test_timeout_cleans_partial_child_stage(tmp_path, monkeypatch):
    roots = []

    def run(module, root, limits):
        roots.append(Path(root))
        stage = Path(root) / "product.stage.x"
        stage.mkdir()
        (stage / "partial").write_bytes(b"partial")
        raise JLegalError("ISOLATED_WALL_TIMEOUT") from None

    monkeypatch.setattr(resources, "run_limited_python", run)
    _error(tmp_path, "ISOLATED_WALL_TIMEOUT", lambda: _compile(tmp_path / "out"))
    assert len(roots) == 1 and not roots[0].exists()
    _no_root(tmp_path / "out")


@pytest.mark.parametrize("code", ["ISOLATED_CPU_LIMIT", "ISOLATED_MEMORY_LIMIT", "ISOLATED_CHILD_FAILED",
                                   "ISOLATED_WALL_TIMEOUT", "ISOLATED_RESOURCE_SETUP_FAILED"])
def test_failed_runner_overrides_success_result(tmp_path, monkeypatch, code):
    failure = JLegalError(code)

    def run(module, root, limits):
        _fake_product(root)
        raise failure from None

    monkeypatch.setattr(resources, "run_limited_python", run)
    assert _error(tmp_path, code, lambda: _compile(tmp_path / "out")) is failure
    _no_root(tmp_path / "out")


@pytest.mark.parametrize("after_publication", [False, True])
def test_body_interruption_preserves_identity_and_published_output(tmp_path, monkeypatch, fake_run, after_publication):
    interrupt = KeyboardInterrupt()
    destination = tmp_path / "out"
    original_publish = isolated.publish_directory_noreplace

    def interrupted(*args):
        if after_publication:
            original_publish(*args)
        raise interrupt

    monkeypatch.setattr(isolated if after_publication else resources,
                        "publish_directory_noreplace" if after_publication else "run_limited_python", interrupted)
    with pytest.raises(KeyboardInterrupt) as caught:
        _compile(destination)
    assert caught.value is interrupt
    if after_publication:
        assert _bytes(destination) == {"payload": b"synthetic product"}
    _no_root(destination, absent=not after_publication)


@pytest.mark.parametrize("body", ["success", "failure"])
@pytest.mark.parametrize("cleanup", ["raise", "noop"])
def test_cleanup_failure_only_replaces_success(tmp_path, monkeypatch, body, cleanup):
    roots = []
    original_rmtree = shutil.rmtree

    def run(module, root, limits):
        roots.append(Path(root))
        _fake_product(root)
        if body == "failure":
            raise JLegalError("ISOLATED_CPU_LIMIT") from None

    def rmtree(*args, **kwargs):
        if cleanup == "raise":
            raise OSError("private: " + str(tmp_path))

    monkeypatch.setattr(resources, "run_limited_python", run)
    monkeypatch.setattr(isolated.shutil, "rmtree", rmtree)
    destination = tmp_path / "out"
    code = "ISOLATED_CLEANUP_FAILED" if body == "success" else "ISOLATED_CPU_LIMIT"
    try:
        _error(tmp_path, code, lambda: _compile(destination))
        assert len(roots) == 1 and roots[0].exists()
        if body == "success":
            assert _bytes(destination) == {"payload": b"synthetic product"}
        else:
            assert not destination.exists()
    finally:
        for root in roots:
            original_rmtree(root)


@pytest.mark.parametrize("body,twice", [("failure", False), ("interrupt", False), ("failure", True), ("success", False)])
def test_cleanup_interruptions_retry_once_and_obey_priority(tmp_path, monkeypatch, body, twice):
    first, second, third = KeyboardInterrupt(), KeyboardInterrupt(), KeyboardInterrupt()
    roots, cleanups = [], []
    original_rmtree = shutil.rmtree

    def run(module, root, limits):
        roots.append(Path(root))
        _fake_product(root)
        if body == "failure":
            raise JLegalError("ISOLATED_CPU_LIMIT") from None
        if body == "interrupt":
            raise first

    def rmtree(root):
        cleanups.append(root)
        if len(cleanups) == 1:
            raise second
        if twice:
            raise third
        return original_rmtree(root)

    monkeypatch.setattr(resources, "run_limited_python", run)
    monkeypatch.setattr(isolated.shutil, "rmtree", rmtree)
    destination = tmp_path / "out"
    try:
        with pytest.raises(KeyboardInterrupt) as caught:
            _compile(destination)
        assert caught.value is (first if body == "interrupt" else second)
        assert len(cleanups) == 2
        if twice:
            assert roots[0].exists()
        else:
            assert not roots[0].exists()
        if body == "success":
            assert _bytes(destination) == {"payload": b"synthetic product"}
        else:
            assert not destination.exists()
    finally:
        if roots and roots[0].exists():
            original_rmtree(roots[0])


# Worker contracts follow below.


def _worker_request(root, operation="compile"):
    if operation == "compile":
        arguments = {
            "input_path": str(root / "source.json"), "adapter": None,
            "corpus_id": "invented", "mapping": None, "mapping_path": None,
            "acquisition": None, "converted_at": None, "rights": None,
        }
    else:
        arguments = {
            "corpus": str(root / "corpus.jsonl"),
            "manifest": str(root / "manifest.json"), "source": None,
        }
    return {"schema": "jlegal-isolated-request/v1", "operation": operation,
            "arguments": arguments}


def _worker_write(root, request):
    raw = json.dumps(request, separators=(",", ":")).encode("utf-8")
    (root / "request.json").write_bytes(raw)
    return raw


def _worker_result(root):
    return json.loads((root / "result.json").read_bytes())


def _worker_refused(root, run):
    assert run() == 3
    assert not (root / "result.json").exists()
    assert not (root / "product").exists()


def _worker_nested(depth):
    value = 0
    for _ in range(depth):
        value = [value]
    return value


@pytest.fixture
def worker_run(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["isolated-worker", str(tmp_path)])

    def run():
        try:
            return worker.main()
        finally:
            captured = capsys.readouterr()
            assert captured.out == ""
            assert captured.err == ""

    return run


@pytest.fixture
def worker_converters(monkeypatch):
    calls = []

    def compile_corpus(**arguments):
        calls.append(("compile", arguments))
        return {"nodes": 2, "corpus_id": arguments["corpus_id"],
                "out_dir": str(arguments["out_dir"]),
                "corpus": str(arguments["out_dir"] / "corpus.jsonl"),
                "manifest": str(arguments["out_dir"] / "manifest.json")}

    def export_okf(**arguments):
        calls.append(("export", arguments))
        return {"nodes": 2, "corpus_sha256": "a" * 64,
                "profile": legal_okf.PROFILE,
                "relations": {"ruleset": RULESET, "ruleset_provisional": RULESET_PROVISIONAL,
                              "definitions": 1, "resolved": 2,
                              "external": 3, "unresolved": 4},
                "out_dir": str(arguments["out_dir"]),
                "okf": str(arguments["out_dir"] / "okf.jsonl"),
                "manifest": str(arguments["out_dir"] / "manifest.json")}

    monkeypatch.setattr(pipeline, "compile_corpus", compile_corpus)
    monkeypatch.setattr(legal_okf, "export_okf", export_okf)
    return calls


@pytest.mark.parametrize("operation", ["compile", "export"])
@pytest.mark.parametrize("all_options", [False, True])
def test_worker_success_forwards_arguments_and_filters_result(
        tmp_path, worker_run, worker_converters, operation, all_options):
    request = _worker_request(tmp_path, operation)
    if all_options:
        if operation == "compile":
            request["arguments"].update(
                adapter="json", mapping={"field": ["value", 7]},
                mapping_path=str(tmp_path / "mapping.json"),
                acquisition={"receipt": {"retrieved_at": STAMP}},
                converted_at=STAMP, rights=copy.deepcopy(RIGHTS))
        else:
            request["arguments"]["source"] = str(tmp_path / "source.json")
    _worker_write(tmp_path, request)
    previous_umask = os.umask(0o022)
    try:
        assert worker_run() == 0
    finally:
        os.umask(previous_umask)
    assert worker_converters == [
        (operation, {**request["arguments"], "out_dir": tmp_path / "product"})]
    assert _worker_result(tmp_path) == _success(operation)
    result_path = tmp_path / "result.json"
    assert stat.S_IMODE(result_path.stat().st_mode) == 0o600
    assert str(tmp_path).encode("utf-8") not in result_path.read_bytes()


@pytest.mark.parametrize("case", [
    "unknown-root", "wrong-schema", "missing-schema", "unknown-operation",
    "arguments-list", "unknown-argument", "missing-argument", "root-list",
    "duplicate-root", "duplicate-option", "depth-35", "broken-json",
])
def test_worker_malformed_request_is_refused(
        tmp_path, worker_run, worker_converters, case):
    request = _worker_request(tmp_path)
    if case == "unknown-root":
        request["extra"] = None
    elif case == "wrong-schema":
        request["schema"] = "jlegal-isolated-request/v2"
    elif case == "missing-schema":
        del request["schema"]
    elif case == "unknown-operation":
        request["operation"] = "verify"
    elif case == "arguments-list":
        request["arguments"] = []
    elif case == "unknown-argument":
        request["arguments"]["extra"] = None
    elif case == "missing-argument":
        del request["arguments"]["rights"]
    elif case == "root-list":
        request = [request]
    elif case == "depth-35":
        request["arguments"]["mapping"] = _worker_nested(33)
    raw = _worker_write(tmp_path, request)
    if case == "duplicate-root":
        raw = raw.replace(b'{"schema":', b'{"schema":"jlegal-isolated-request/v1","schema":', 1)
    elif case == "duplicate-option":
        raw = raw.replace(b'"mapping":null', b'"mapping":{"key":1,"key":1}', 1)
    elif case == "broken-json":
        raw = raw[:-1]
    (tmp_path / "request.json").write_bytes(raw)
    _worker_refused(tmp_path, worker_run)
    assert worker_converters == []


@pytest.mark.parametrize("case", [
    "missing", "directory", "symlink", "invalid-utf8", "utf16", "bom",
])
def test_worker_request_file_and_encoding_are_checked(
        tmp_path, worker_run, worker_converters, case):
    path = tmp_path / "request.json"
    raw = json.dumps(_worker_request(tmp_path)).encode("utf-8")
    if case == "directory":
        path.mkdir()
    elif case == "symlink":
        target = tmp_path / "target.json"
        target.write_bytes(raw)
        path.symlink_to(target)
    elif case == "invalid-utf8":
        path.write_bytes(raw + b"\xff")
    elif case == "utf16":
        path.write_bytes(raw.decode("utf-8").encode("utf-16"))
    elif case == "bom":
        path.write_bytes(b"\xef\xbb\xbf" + raw)
    _worker_refused(tmp_path, worker_run)
    assert worker_converters == []


def test_worker_request_open_permission_error_is_refused(
        tmp_path, monkeypatch, worker_run, worker_converters):
    _worker_write(tmp_path, _worker_request(tmp_path))
    original_open = os.open
    calls = []

    def denied(path, flags, *args, **kwargs):
        if Path(path) == tmp_path / "request.json":
            calls.append(Path(path))
            raise PermissionError("unavailable")
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(worker.os, "open", denied)
    _worker_refused(tmp_path, worker_run)
    assert calls == [tmp_path / "request.json"]
    assert worker_converters == []


@pytest.mark.parametrize("digits", [1300, 1301])
@pytest.mark.parametrize("sign", ["", "-"])
def test_worker_integer_digit_limit_is_independent_of_runtime_limit(
        tmp_path, worker_run, worker_converters, digits, sign):
    raw = json.dumps(_worker_request(tmp_path)).encode("utf-8")
    numeral = sign + "1" * digits
    raw = raw.replace(b'"mapping": null', b'"mapping": ' + numeral.encode("ascii"))
    (tmp_path / "request.json").write_bytes(raw)
    previous_limit = sys.get_int_max_str_digits() if hasattr(sys, "get_int_max_str_digits") else None
    if previous_limit is not None:
        sys.set_int_max_str_digits(6000)
    try:
        if digits == 1300:
            assert worker_run() == 0
            assert worker_converters[0][1]["mapping"] == int(numeral)
            assert _worker_result(tmp_path) == _success()
        else:
            _worker_refused(tmp_path, worker_run)
            assert worker_converters == []
    finally:
        if previous_limit is not None:
            sys.set_int_max_str_digits(previous_limit)


@pytest.mark.parametrize("number", ["1e400", "-1e400", "NaN", "Infinity", "-Infinity"])
def test_worker_nonfinite_numbers_are_refused(
        tmp_path, worker_run, worker_converters, number):
    raw = json.dumps(_worker_request(tmp_path)).encode("utf-8")
    raw = raw.replace(b'"mapping": null', b'"mapping": ' + number.encode("ascii"))
    (tmp_path / "request.json").write_bytes(raw)
    _worker_refused(tmp_path, worker_run)
    assert worker_converters == []


@pytest.mark.parametrize("operation,name", [
    ("compile", "input_path"), ("compile", "mapping_path"),
    ("export", "corpus"), ("export", "manifest"), ("export", "source"),
])
@pytest.mark.parametrize("kind", ["relative", "nul"])
def test_worker_transport_paths_must_be_absolute_and_nul_free(
        tmp_path, worker_run, worker_converters, operation, name, kind):
    request = _worker_request(tmp_path, operation)
    request["arguments"][name] = "relative.json" if kind == "relative" else str(tmp_path / "bad\x00.json")
    _worker_write(tmp_path, request)
    _worker_refused(tmp_path, worker_run)
    assert worker_converters == []


@pytest.mark.parametrize("operation,name", [
    ("compile", "input_path"), ("compile", "mapping_path"),
    ("compile", "corpus_id"), ("compile", "adapter"),
    ("compile", "converted_at"), ("export", "corpus"),
    ("export", "manifest"), ("export", "source"),
])
@pytest.mark.parametrize("value", [True, 1, 1.5, [], {}])
def test_worker_scalar_arguments_require_exact_string_types(
        tmp_path, worker_run, worker_converters, operation, name, value):
    request = _worker_request(tmp_path, operation)
    request["arguments"][name] = value
    _worker_write(tmp_path, request)
    _worker_refused(tmp_path, worker_run)
    assert worker_converters == []


@pytest.mark.parametrize("operation,name", [
    ("compile", "input_path"), ("compile", "corpus_id"),
    ("export", "corpus"), ("export", "manifest"),
])
def test_worker_required_arguments_reject_null(
        tmp_path, worker_run, worker_converters, operation, name):
    request = _worker_request(tmp_path, operation)
    request["arguments"][name] = None
    _worker_write(tmp_path, request)
    _worker_refused(tmp_path, worker_run)
    assert worker_converters == []


@pytest.mark.parametrize("name", ["schema", "operation"])
@pytest.mark.parametrize("value", [True, 1, None, [], {}])
def test_worker_root_scalars_require_strings(
        tmp_path, worker_run, worker_converters, name, value):
    request = _worker_request(tmp_path)
    request[name] = value
    _worker_write(tmp_path, request)
    _worker_refused(tmp_path, worker_run)
    assert worker_converters == []


@pytest.mark.parametrize("name", ["mapping", "acquisition", "rights"])
@pytest.mark.parametrize("value", [
    "\ud800", {"\udfff": "value"}, {"nested": [{"value": "\ud800"}]},
    {"nested": [{"\udfff": "value"}]},
])
def test_worker_surrogates_are_rejected_everywhere_in_options(
        tmp_path, worker_run, worker_converters, name, value):
    request = _worker_request(tmp_path)
    request["arguments"][name] = value
    _worker_write(tmp_path, request)
    _worker_refused(tmp_path, worker_run)
    assert worker_converters == []


def test_worker_surrogate_corpus_id_is_protocol_refusal(tmp_path, worker_run, worker_converters):
    request = _worker_request(tmp_path)
    request["arguments"]["corpus_id"] = "\ud800"
    _worker_write(tmp_path, request)
    _worker_refused(tmp_path, worker_run)
    assert worker_converters == []


def test_worker_depth_34_reaches_converter(
        tmp_path, worker_run, worker_converters):
    request = _worker_request(tmp_path)
    request["arguments"]["mapping"] = _worker_nested(32)
    _worker_write(tmp_path, request)
    assert worker_run() == 0
    assert worker_converters == [
        ("compile", {**request["arguments"], "out_dir": tmp_path / "product"})]
    assert _worker_result(tmp_path) == _success()


@pytest.mark.parametrize("option,value", [
    ("mapping", {"text": "x" * (1024 * 1024 + 1)}),
    ("mapping", "x"), ("rights", []),
], ids=["mapping-over-option-budget", "mapping-string", "rights-list"])
def test_worker_leaves_option_semantics_to_real_compiler(
        tmp_path, monkeypatch, worker_run, json_source, option, value):
    request = _worker_request(tmp_path)
    request["arguments"].update(input_path=str(json_source), adapter="json")
    request["arguments"][option] = value
    raw = _worker_write(tmp_path, request)
    assert len(raw) < 4194304
    real_compile = pipeline.compile_corpus
    calls = []

    def compile_corpus(**arguments):
        calls.append(arguments)
        return real_compile(**arguments)

    monkeypatch.setattr(pipeline, "compile_corpus", compile_corpus)
    assert worker_run() == 0
    assert calls == [{**request["arguments"], "out_dir": tmp_path / "product"}]
    assert _worker_result(tmp_path) == _failure()
    assert not (tmp_path / "product").exists()


@pytest.mark.parametrize("extra", [0, 1])
def test_worker_request_byte_limit_is_inclusive(
        tmp_path, worker_run, worker_converters, extra):
    raw = _worker_write(tmp_path, _worker_request(tmp_path))
    raw += b" " * (4194304 + extra - len(raw))
    (tmp_path / "request.json").write_bytes(raw)
    assert len(raw) == 4194304 + extra
    if extra:
        _worker_refused(tmp_path, worker_run)
        assert worker_converters == []
    else:
        assert worker_run() == 0
        assert len(worker_converters) == 1
        assert _worker_result(tmp_path) == _success()


def test_worker_existing_result_is_preserved(
        tmp_path, worker_run, worker_converters):
    _worker_write(tmp_path, _worker_request(tmp_path))
    result = tmp_path / "result.json"
    result.write_bytes(b"existing result")
    assert worker_run() == 4
    assert len(worker_converters) == 1
    assert result.read_bytes() == b"existing result"


@pytest.mark.parametrize("exception,code", [
    (JLegalError, "ISOLATED_INPUT_REFUSED"),
    (RuntimeError, "ISOLATED_WORKER_FAILED"),
])
@pytest.mark.parametrize("operation", ["compile", "export"])
def test_worker_conversion_errors_have_only_fixed_diagnostics(
        tmp_path, monkeypatch, worker_run, operation, exception, code):
    _worker_write(tmp_path, _worker_request(tmp_path, operation))

    def fail(**arguments):
        raise exception("X: " + str(tmp_path))

    module, name = ((pipeline, "compile_corpus") if operation == "compile"
                    else (legal_okf, "export_okf"))
    monkeypatch.setattr(module, name, fail)
    assert worker_run() == 0
    assert _worker_result(tmp_path) == _failure(code, operation)
    assert str(tmp_path).encode("utf-8") not in (tmp_path / "result.json").read_bytes()


@pytest.mark.parametrize("operation", ["compile", "export"])
def test_worker_conversion_memory_error_propagates(
        tmp_path, monkeypatch, worker_run, operation):
    _worker_write(tmp_path, _worker_request(tmp_path, operation))

    def fail(**arguments):
        raise MemoryError("allocation refused")

    module, name = ((pipeline, "compile_corpus") if operation == "compile"
                    else (legal_okf, "export_okf"))
    monkeypatch.setattr(module, name, fail)
    with pytest.raises(MemoryError):
        worker_run()
    assert not (tmp_path / "result.json").exists()


def test_worker_compile_corpus_id_mismatch_is_worker_failure(
        tmp_path, monkeypatch, worker_run):
    _worker_write(tmp_path, _worker_request(tmp_path))
    monkeypatch.setattr(pipeline, "compile_corpus",
                        lambda **arguments: {"nodes": 2, "corpus_id": "different"})
    assert worker_run() == 0
    assert _worker_result(tmp_path) == _failure("ISOLATED_WORKER_FAILED")


@pytest.mark.parametrize("extra", [0, 1, 20])
def test_worker_short_reads_keep_one_cumulative_request_budget(
        tmp_path, monkeypatch, worker_run, worker_converters, extra):
    raw = _worker_write(tmp_path, _worker_request(tmp_path))
    limit = len(raw)
    raw += b" " * extra
    monkeypatch.setattr(worker, "REQUEST_MAX_BYTES", limit)
    original_fdopen = os.fdopen
    reads = []
    descriptors = []

    class ShortReader:
        consumed = 0

        def __enter__(self):
            return self

        def __exit__(self, *arguments):
            return False

        def read(self, size):
            assert 0 < size <= limit + 1 - self.consumed
            reads.append(size)
            chunk = raw[self.consumed:self.consumed + min(size, 7)]
            self.consumed += len(chunk)
            assert self.consumed <= limit + 1
            return chunk

    reader = ShortReader()

    def fdopen(descriptor, mode, *args, **kwargs):
        if mode == "rb":
            assert kwargs == {"buffering": 0, "closefd": False}
            assert not args
            descriptors.append(descriptor)
            return reader
        return original_fdopen(descriptor, mode, *args, **kwargs)

    monkeypatch.setattr(worker.os, "fdopen", fdopen)
    if extra:
        _worker_refused(tmp_path, worker_run)
        assert worker_converters == []
        assert reader.consumed == limit + 1
    else:
        assert worker_run() == 0
        assert len(worker_converters) == 1
        assert reader.consumed == limit
        assert _worker_result(tmp_path) == _success()
    assert len(reads) > 2
    assert len(descriptors) == 1
    with pytest.raises(OSError):
        os.fstat(descriptors[0])


def test_worker_fifo_is_opened_nonblocking_and_never_read(
        tmp_path, monkeypatch, worker_run, worker_converters):
    request_path = tmp_path / "request.json"
    os.mkfifo(request_path)
    original_open = os.open
    opened = []
    reads = []

    def open_request(path, flags, *args, **kwargs):
        assert Path(path) == request_path
        assert flags & os.O_NONBLOCK
        opened.append(Path(path))
        return original_open(path, flags, *args, **kwargs)

    def forbidden_read(*args, **kwargs):
        reads.append(args)
        pytest.fail("FIFO must be refused before a reader is created")

    monkeypatch.setattr(worker.os, "open", open_request)
    monkeypatch.setattr(worker.os, "fdopen", forbidden_read)
    _worker_refused(tmp_path, worker_run)
    assert opened == [request_path]
    assert reads == []
    assert worker_converters == []


@pytest.mark.parametrize("exception", [ValueError, RecursionError])
def test_worker_json_decoder_failures_are_refused(
        tmp_path, monkeypatch, worker_run, worker_converters, exception):
    _worker_write(tmp_path, _worker_request(tmp_path))
    calls = []

    def fail(*args, **kwargs):
        calls.append(True)
        raise exception("decoder refused")

    monkeypatch.setattr(worker.json, "loads", fail)
    _worker_refused(tmp_path, worker_run)
    assert calls == [True]
    assert worker_converters == []


@pytest.mark.parametrize("exception", [OSError, MemoryError])
def test_worker_result_write_failure_contract(
        tmp_path, monkeypatch, worker_run, worker_converters, exception):
    _worker_write(tmp_path, _worker_request(tmp_path))
    writes = []

    def fail(path, raw):
        writes.append((path, json.loads(raw)))
        raise exception("result unavailable")

    monkeypatch.setattr(worker, "_write_exclusive", fail)
    if exception is MemoryError:
        with pytest.raises(MemoryError):
            worker_run()
    else:
        assert worker_run() == 4
    assert writes == [(tmp_path / "result.json", _success())]
    assert len(worker_converters) == 1
    assert not (tmp_path / "result.json").exists()
