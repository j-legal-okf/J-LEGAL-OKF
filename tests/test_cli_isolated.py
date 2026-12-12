"""Opt-in CLI isolation contracts using synthetic inputs and recorder stubs."""

import json
from pathlib import Path
import sys

import pytest

from jlegal_okf import cli, isolated, resources
from jlegal_okf.errors import JLegalError
from jlegal_okf.legal_okf import PROFILE
from jlegal_okf.relations_index import RULESET, RULESET_PROVISIONAL
from jlegal_okf.resources import ResourceLimits


SOURCE = Path(__file__).parents[1] / "examples" / "synthetic_egov_law.xml"
STAMP = "2024-01-01T00:00:00Z"
PRODUCTS = {
    "corpus": "corpus.jsonl", "crosswalk": "crosswalk.jsonl",
    "projection": "projection.jsonl", "manifest": "manifest.json",
}
LEGACY_OPTIONS = {
    "compile": (
        "--input", "--adapter", "--mapping", "--acquisition", "--law-id",
        "--out-dir", "--corpus-id", "--rights", "--converted-at",
    ),
    "export-okf": ("--corpus", "--manifest", "--out-dir", "--source"),
}
LIMIT_CASES = [
    ([], ResourceLimits()),
    (["--cpu-seconds", "7", "--wall-seconds", "2.5", "--address-space-bytes", "268435456"],
     ResourceLimits(7, 2.5, 268435456)),
    (["--cpu-seconds", "7"], ResourceLimits(cpu_seconds=7)),
    (["--wall-seconds", "2.5"], ResourceLimits(wall_seconds=2.5)),
    (["--address-space-bytes", "268435456"], ResourceLimits(address_space_bytes=268435456)),
]


def _compile_argv(out_dir):
    return [
        "compile", str(SOURCE), "--adapter", "egov_xml", "--corpus-id", "synthetic",
        "--converted-at", STAMP, "--out-dir", str(out_dir),
    ]


def _export_argv(out_dir, compiled=None):
    compiled = compiled or {
        "corpus": str(out_dir.parent / "missing-corpus.jsonl"),
        "manifest": str(out_dir.parent / "missing-manifest.json"),
    }
    return [
        "export-okf", "--corpus", compiled["corpus"], "--manifest", compiled["manifest"],
        "--out-dir", str(out_dir), "--source", str(SOURCE),
    ]


def _argv(command, out_dir):
    return _compile_argv(out_dir) if command == "compile" else _export_argv(out_dir)


def _bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def _result(command, out_dir, corpus_id="synthetic"):
    if command == "compile":
        return {
            "out_dir": str(out_dir), "nodes": 4, "corpus_id": corpus_id,
            **{key: str(Path(out_dir) / name) for key, name in PRODUCTS.items()},
        }
    return {"bundle": str(out_dir), "nodes": 4, "corpus_sha256": "a" * 64, "profile": PROFILE,
            "relations": {"ruleset": RULESET, "ruleset_provisional": RULESET_PROVISIONAL,
                          "definitions": 1, "resolved": 2,
                          "external": 3, "unresolved": 4}}


def _forbidden(*args, **kwargs):
    pytest.fail("unexpected API or loader call")


@pytest.mark.skipif(sys.platform != "linux", reason="Linux resource-limit contract")
def test_real_cli_isolated_compile_matches_ordinary(tmp_path, capsys):
    outputs = []
    directories = [tmp_path / "ordinary", tmp_path / "isolated"]
    for directory, extra in zip(directories, [[], ["--isolated"]]):
        assert cli.main([*_compile_argv(directory), *extra]) == 0
        captured = capsys.readouterr()
        assert captured.err == ""
        result = json.loads(captured.out)
        assert set(result) == {"out_dir", "nodes", "corpus_id", *PRODUCTS}
        assert result["out_dir"] == str(directory)
        for key, name in PRODUCTS.items():
            assert result[key] == str(directory / name)
        outputs.append(result)
    assert outputs[0]["nodes"] == outputs[1]["nodes"] == 4
    assert outputs[0]["corpus_id"] == outputs[1]["corpus_id"] == "synthetic"
    assert set(_bytes(directories[0])) == set(PRODUCTS.values())
    assert _bytes(directories[0]) == _bytes(directories[1])


@pytest.mark.skipif(sys.platform != "linux", reason="Linux resource-limit contract")
def test_real_cli_isolated_export_matches_ordinary(tmp_path, capsys):
    assert cli.main(_compile_argv(tmp_path / "corpus")) == 0
    compiled = json.loads(capsys.readouterr().out)
    outputs = []
    directories = [tmp_path / "ordinary", tmp_path / "isolated"]
    for directory, extra in zip(directories, [[], ["--isolated"]]):
        assert cli.main([*_export_argv(directory, compiled), *extra]) == 0
        captured = capsys.readouterr()
        assert captured.err == ""
        result = json.loads(captured.out)
        assert set(result) == {"bundle", "nodes", "corpus_sha256", "profile", "relations"}
        assert set(result["relations"]) == {
            "ruleset", "ruleset_provisional", "definitions", "resolved", "external", "unresolved",
        }
        assert result["relations"]["ruleset_provisional"] is True
        assert result["bundle"] == str(directory)
        outputs.append(result)
    assert {key: outputs[0][key] for key in ("nodes", "corpus_sha256", "profile", "relations")} == {
        key: outputs[1][key] for key in ("nodes", "corpus_sha256", "profile", "relations")}
    assert outputs[0]["nodes"] == 4
    assert outputs[0]["profile"] == PROFILE
    assert _bytes(directories[0])
    assert _bytes(directories[0]) == _bytes(directories[1])


@pytest.mark.parametrize("options,limits", LIMIT_CASES,
                         ids=["defaults", "all", "cpu", "wall", "address-space"])
def test_compile_forwards_options_and_limits(tmp_path, monkeypatch, capsys, options, limits):
    mapping = {"law_id": "SyntheticLaw001"}
    acquisition = {"schema": "jlegal-egov-acquisition/v1", "official_law_id": "SyntheticLaw001"}
    rights = {"source_license": "Public Data License 1.0", "bundle_license": "Apache-2.0",
              "redistribution_allowed": True, "commercial_use_allowed": None}
    paths = {}
    for name, value in (("mapping", mapping), ("acquisition", acquisition), ("rights", rights)):
        paths[name] = tmp_path / (name + ".json")
        paths[name].write_text(json.dumps(value), encoding="utf-8")
    calls = []

    def record(mode, input_path, **kwargs):
        calls.append((mode, {"input_path": input_path, **kwargs}))
        return _result("compile", kwargs["out_dir"], kwargs["corpus_id"])

    monkeypatch.setattr(cli, "compile_corpus", lambda *args, **kwargs: record("ordinary", *args, **kwargs))
    monkeypatch.setattr(cli, "compile_isolated", lambda *args, **kwargs: record("isolated", *args, **kwargs))
    out_dir = tmp_path / "out"
    argv = _compile_argv(out_dir)
    for name, path in paths.items():
        argv.extend(["--" + name, str(path)])
    for extra in ([], ["--isolated", *options]):
        assert cli.main([*argv, *extra]) == 0
        captured = capsys.readouterr()
        assert captured.err == ""
        assert json.loads(captured.out) == _result("compile", out_dir)
    expected = {
        "input_path": str(SOURCE), "adapter": "egov_xml", "out_dir": str(out_dir),
        "corpus_id": "synthetic", "mapping": mapping, "mapping_path": paths["mapping"],
        "acquisition": acquisition, "rights": rights, "converted_at": STAMP,
    }
    assert calls == [("ordinary", expected), ("isolated", {**expected, "limits": limits})]


@pytest.mark.parametrize("case", ["stem", "law-id", "corpus-over-law-id"])
def test_compile_identity_fallback_is_unchanged(tmp_path, monkeypatch, capsys, case):
    calls = []

    def record(mode, input_path, **kwargs):
        calls.append((mode, {"input_path": input_path, **kwargs}))
        return _result("compile", kwargs["out_dir"], kwargs["corpus_id"])

    monkeypatch.setattr(cli, "compile_corpus", lambda *args, **kwargs: record("ordinary", *args, **kwargs))
    monkeypatch.setattr(cli, "compile_isolated", lambda *args, **kwargs: record("isolated", *args, **kwargs))
    out_dir = tmp_path / "out"
    argv = ["compile", "--input", str(SOURCE), "--adapter", "egov_xml", "--out-dir", str(out_dir)]
    mapping = None
    corpus_id = SOURCE.stem
    if case != "stem":
        argv.extend(["--law-id", "SyntheticLaw001"])
        mapping = {"law_id": "SyntheticLaw001"}
        corpus_id = "SyntheticLaw001"
    if case == "corpus-over-law-id":
        argv.extend(["--corpus-id", "explicit"])
        corpus_id = "explicit"
    for extra in ([], ["--isolated"]):
        assert cli.main([*argv, *extra]) == 0
        assert json.loads(capsys.readouterr().out)["corpus_id"] == corpus_id
    expected = {
        "input_path": str(SOURCE), "adapter": "egov_xml", "out_dir": str(out_dir),
        "corpus_id": corpus_id, "mapping": mapping, "mapping_path": None,
        "acquisition": None, "rights": None, "converted_at": None,
    }
    assert calls == [("ordinary", expected), ("isolated", {**expected, "limits": ResourceLimits()})]


@pytest.mark.parametrize("options,limits", LIMIT_CASES,
                         ids=["defaults", "all", "cpu", "wall", "address-space"])
def test_export_forwards_options_and_limits(tmp_path, monkeypatch, capsys, options, limits):
    calls = []

    def record(mode, corpus, manifest, out_dir, **kwargs):
        calls.append((mode, {"corpus": corpus, "manifest": manifest, "out_dir": out_dir, **kwargs}))
        return _result("export-okf", out_dir)

    monkeypatch.setattr(cli, "export_okf", lambda *args, **kwargs: record("ordinary", *args, **kwargs))
    monkeypatch.setattr(cli, "export_isolated", lambda *args, **kwargs: record("isolated", *args, **kwargs))
    out_dir = tmp_path / "out"
    for extra in ([], ["--isolated", *options]):
        assert cli.main([*_export_argv(out_dir), *extra]) == 0
        captured = capsys.readouterr()
        assert captured.err == ""
        assert json.loads(captured.out) == _result("export-okf", out_dir)
    expected = {
        "corpus": str(tmp_path / "missing-corpus.jsonl"),
        "manifest": str(tmp_path / "missing-manifest.json"),
        "out_dir": str(out_dir), "source": str(SOURCE),
    }
    assert calls == [("ordinary", expected), ("isolated", {**expected, "limits": limits})]


@pytest.mark.parametrize("command", ["compile", "export-okf"])
@pytest.mark.parametrize("option,value", [
    ("--cpu-seconds", "7"), ("--wall-seconds", "2.5"), ("--address-space-bytes", "268435456"),
])
def test_resource_options_require_isolation_before_work(
        tmp_path, monkeypatch, capsys, command, option, value):
    for name in ("compile_corpus", "export_okf", "compile_isolated", "export_isolated"):
        monkeypatch.setattr(cli, name, _forbidden)
    out_dir = tmp_path / "out"
    argv = _argv(command, out_dir)
    if command == "compile":
        argv[1] = str(tmp_path / "missing-source.xml")
        for name in ("mapping", "acquisition", "rights"):
            argv.extend(["--" + name, str(tmp_path / ("missing-" + name + ".json"))])
            monkeypatch.setattr(cli, "_" + name, _forbidden)
    assert cli.main([*argv, option, value]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "ISOLATED_OPTIONS_REQUIRE_ISOLATED" in captured.err
    assert not out_dir.exists()


@pytest.mark.parametrize("command", ["compile", "export-okf"])
@pytest.mark.parametrize("option,value", [
    ("--cpu-seconds", "0"), ("--cpu-seconds", "-1"), ("--address-space-bytes", "0"),
    ("--wall-seconds", "0"), ("--wall-seconds", "nan"), ("--wall-seconds", "inf"),
])
def test_invalid_cli_limits_are_usage_errors(tmp_path, monkeypatch, capsys, command, option, value):
    for name in ("compile_corpus", "export_okf", "compile_isolated", "export_isolated"):
        monkeypatch.setattr(cli, name, _forbidden)
    out_dir = tmp_path / "out"
    assert cli.main([*_argv(command, out_dir), "--isolated", option, value]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "ISOLATED_LIMITS_INVALID" in captured.err
    assert not out_dir.exists()


@pytest.mark.parametrize("command", ["compile", "export-okf"])
def test_existing_destination_is_refused_before_child(tmp_path, monkeypatch, capsys, command):
    monkeypatch.setattr(resources, "_check_supported", lambda: None)
    monkeypatch.setattr(resources, "run_limited_python", _forbidden)
    destinations = []
    original = isolated._destination

    def destination(out_dir):
        destinations.append(out_dir)
        return original(out_dir)

    monkeypatch.setattr(isolated, "_destination", destination)
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "existing.txt").write_bytes(b"existing content")
    before = _bytes(out_dir)
    assert cli.main([*_argv(command, out_dir), "--isolated"]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "PUBLICATION_DESTINATION_EXISTS" in captured.err
    assert destinations == [str(out_dir)]
    assert _bytes(out_dir) == before
    assert list(tmp_path.glob("out.isolated.*")) == []


def test_ordinary_cli_compile_and_export_do_not_call_isolated_apis(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "compile_isolated", _forbidden)
    monkeypatch.setattr(cli, "export_isolated", _forbidden)
    assert cli.main(_compile_argv(tmp_path / "corpus")) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    compiled = json.loads(captured.out)
    assert compiled["nodes"] == 4
    assert cli.main(_export_argv(tmp_path / "bundle", compiled)) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["nodes"] == 4


def _legacy_prefixes():
    for command, options in LEGACY_OPTIONS.items():
        for option in options:
            for length in range(3, len(option) + 1):
                prefix = option[:length]
                if sum(candidate.startswith(prefix) for candidate in options) == 1:
                    yield command, option, prefix


def _parser_argv(command):
    values = {
        "--input": "source.xml", "--adapter": "egov_xml", "--mapping": "mapping.json",
        "--acquisition": "acquisition.json", "--law-id": "SyntheticLaw001",
        "--out-dir": "out", "--corpus-id": "synthetic", "--rights": "rights.json",
        "--converted-at": STAMP, "--corpus": "corpus.jsonl", "--manifest": "manifest.json",
        "--source": "source.xml",
    }
    return [command, *(token for option in LEGACY_OPTIONS[command] for token in (option, values[option]))]


def test_legacy_option_table_preserves_the_original_long_options():
    assert {command: set(options) for command, options in cli._LEGACY_LONG_OPTIONS.items()} == {
        command: set(options) for command, options in LEGACY_OPTIONS.items()}


@pytest.mark.parametrize("command,option,prefix", list(_legacy_prefixes()))
@pytest.mark.parametrize("joined", [False, True], ids=["separate", "equals"])
def test_every_unique_legacy_prefix_keeps_its_destination(command, option, prefix, joined):
    parser = cli.build_parser()
    full = _parser_argv(command)
    expected = parser.parse_args(cli._expand_legacy_options(full, parser))
    abbreviated = list(full)
    index = abbreviated.index(option)
    value = abbreviated[index + 1]
    abbreviated[index:index + 2] = [prefix + "=" + value] if joined else [prefix, value]
    parsed = parser.parse_args(cli._expand_legacy_options(abbreviated, parser))
    assert getattr(parsed, option[2:].replace("-", "_")) == value
    assert vars(parsed) == vars(expected)


@pytest.mark.parametrize("command", ["compile", "export-okf"])
def test_exact_current_long_options_are_not_rewritten(command):
    parser = cli.build_parser()
    options = (*LEGACY_OPTIONS[command], "--help", "--isolated", "--cpu-seconds",
               "--wall-seconds", "--address-space-bytes")
    for option in options:
        for token in (option, option + "=value"):
            argv = [command, token]
            assert cli._expand_legacy_options(argv, parser) == argv


@pytest.mark.parametrize("command", ["compile", "export-okf"])
def test_new_unique_prefixes_are_parsed_by_argparse(command):
    parser = cli.build_parser()
    argv = [*_parser_argv(command), "--is", "--cp", "7", "--w=2.5", "--add", "268435456"]
    expanded = cli._expand_legacy_options(argv, parser)
    assert expanded == argv
    parsed = parser.parse_args(expanded)
    assert parsed.isolated is True
    assert parsed.cpu_seconds == 7
    assert parsed.wall_seconds == 2.5
    assert parsed.address_space_bytes == 268435456


@pytest.mark.parametrize("command,prefix,expanded", [
    ("compile", "--i", "--input"), ("export-okf", "--c", "--corpus"),
])
def test_legacy_expansion_stops_at_bare_double_dash(command, prefix, expanded):
    parser = cli.build_parser()
    argv = [command, prefix + "=value=part", "--", prefix, "--ad", "--is=value"]
    assert cli._expand_legacy_options(argv, parser) == [
        command, expanded + "=value=part", "--", prefix, "--ad", "--is=value"]


@pytest.mark.parametrize("command", ["validate-source", "validate", "fetch", "validate-okf"])
def test_legacy_expansion_leaves_other_subcommands_untouched(command):
    argv = [command, "--i", "--ad=egov_xml", "--c", "value"]
    assert cli._expand_legacy_options(argv, cli.build_parser()) == argv


@pytest.mark.parametrize("command", ["compile", "export-okf"])
@pytest.mark.parametrize("implicit_argv", [False, True], ids=["explicit-argv", "sys-argv"])
def test_main_uses_legacy_expansion_and_new_prefixes(
        tmp_path, monkeypatch, capsys, command, implicit_argv):
    calls = []
    out_dir = tmp_path / "out"
    if command == "compile":
        def record(input_path, **kwargs):
            calls.append({"input_path": input_path, **kwargs})
            return _result(command, kwargs["out_dir"], kwargs["corpus_id"])

        monkeypatch.setattr(cli, "compile_corpus", _forbidden)
        monkeypatch.setattr(cli, "compile_isolated", record)
        argv = ["compile", "--i", str(SOURCE), "--ad", "egov_xml", "--out-dir", str(out_dir)]
    else:
        def record(corpus, manifest, out_dir, **kwargs):
            calls.append({"corpus": corpus, "manifest": manifest, "out_dir": out_dir, **kwargs})
            return _result(command, out_dir)

        monkeypatch.setattr(cli, "export_okf", _forbidden)
        monkeypatch.setattr(cli, "export_isolated", record)
        argv = ["export-okf", "--c", "corpus.jsonl", "--manifest", "manifest.json",
                "--out-dir", str(out_dir), "--source", str(SOURCE)]
    argv.extend(["--is", "--cp", "7", "--w", "2.5", "--add", "268435456"])
    if implicit_argv:
        monkeypatch.setattr(sys, "argv", ["jlegal", *argv])
        assert cli.main() == 0
    else:
        assert cli.main(argv) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["nodes"] == 4
    assert len(calls) == 1
    assert calls[0]["limits"] == ResourceLimits(7, 2.5, 268435456)
    if command == "compile":
        assert calls[0]["input_path"] == str(SOURCE)
        assert calls[0]["adapter"] == "egov_xml"
    else:
        assert calls[0]["corpus"] == "corpus.jsonl"


@pytest.mark.parametrize("command", ["compile", "export-okf"])
@pytest.mark.parametrize("code", ["ISOLATED_WALL_TIMEOUT", "ISOLATED_LIMITS_INVALID"])
@pytest.mark.parametrize("options", [[], ["--cpu-seconds", "7"]], ids=["default-limits", "valid-limits"])
def test_isolated_api_failures_keep_operational_exit_code(
        tmp_path, monkeypatch, capsys, command, code, options):
    calls = []

    def fail(*args, **kwargs):
        calls.append(kwargs["limits"])
        raise JLegalError(code)

    name = "compile_isolated" if command == "compile" else "export_isolated"
    monkeypatch.setattr(cli, name, fail)
    out_dir = tmp_path / "out"
    assert cli.main([*_argv(command, out_dir), "--isolated", *options]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: " + code + "\n"
    assert calls == [ResourceLimits(cpu_seconds=7) if options else ResourceLimits()]
    assert not out_dir.exists()
