"""Relations bundles bind their canonical records to the admitted source XML."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

import pytest

from jlegal_okf import cli, egov, isolated, legal_okf, pipeline
from jlegal_okf.assurance import conformance
from jlegal_okf.legal_okf import LegalOKFError, export_okf, validate_okf
from jlegal_okf.model import canonical_json
from jlegal_okf.pipeline import compile_corpus, read_jsonl
from jlegal_okf.relations_index import RelationsError, build_relations, parse_relations, relations_bytes
from jlegal_okf.resources import ResourceLimits


LAW_ID = "synthetic-relations-bundle"
STAMP = "2024-01-01T00:00:00Z"
RIGHTS = {
    "source_license": "Public Data License 1.0", "bundle_license": "Apache-2.0",
    "redistribution_allowed": True, "commercial_use_allowed": None,
}
COUNTS = {"ruleset": "1-dev", "ruleset_provisional": True,
          "definitions": 3, "resolved": 4, "external": 3, "unresolved": 1}
LAW_XML = """<Law LawType="Act"><LawNum>令和元年法律第一号</LawNum><LawBody>
<LawTitle>甲法</LawTitle><MainProvision><Chapter Num="1"><ChapterTitle>第一章</ChapterTitle>
<Article Num="1"><ArticleTitle>第一条</ArticleTitle><Paragraph Num="1"><ParagraphNum>１</ParagraphNum>
<ParagraphSentence><Sentence>この法律において、次の各号に掲げる用語の意義は、当該各号に定めるところによる。</Sentence></ParagraphSentence>
<Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Column><Sentence>処分</Sentence></Column><Column><Sentence>行政庁の処分をいう。</Sentence></Column></ItemSentence></Item>
<Item Num="2"><ItemTitle>二</ItemTitle><ItemSentence><Column><Sentence>申請</Sentence></Column><Column><Sentence>求める行為をいう。</Sentence></Column></ItemSentence></Item>
<Item Num="3"><ItemTitle>三</ItemTitle><ItemSentence><Sentence>一列だけ。</Sentence></ItemSentence></Item>
</Paragraph></Article>
<Article Num="2"><ArticleTitle>第二条</ArticleTitle>
<Paragraph Num="1"><ParagraphNum>１</ParagraphNum><ParagraphSentence><Sentence>この法律において「手続」とは、申請する行為をいう。</Sentence></ParagraphSentence></Paragraph>
<Paragraph Num="2"><ParagraphNum>２</ParagraphNum><ParagraphSentence><Sentence>通常の規定。</Sentence></ParagraphSentence></Paragraph>
</Article>
<Article Num="3"><ArticleTitle>第三条</ArticleTitle><Paragraph Num="1"><ParagraphNum>１</ParagraphNum><ParagraphSentence>
<Sentence>この法律第一条の規定により申請する。</Sentence><Sentence>前条各項の規定を準用する。</Sentence>
<Sentence>乙法第三条及び第四条の規定により申請する。</Sentence><Sentence>乙法第三条から第五条まで。</Sentence>
<Sentence>前各条の規定による。</Sentence>
</ParagraphSentence></Paragraph></Article>
</Chapter></MainProvision></LawBody></Law>"""


def _compile(tmp_path, *, xml=LAW_XML, rights=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    source = tmp_path / "source.xml"
    source.write_bytes(xml.encode("utf-8"))
    compiled = compile_corpus(
        source, adapter="egov_xml", out_dir=tmp_path / "corpus",
        corpus_id="synthetic-relations", mapping={"law_id": LAW_ID},
        converted_at=STAMP, rights=rights,
    )
    return source, compiled


def _export(tmp_path, source, compiled, *, name="bundle"):
    return export_okf(compiled["corpus"], compiled["manifest"], tmp_path / name, source=source)


@pytest.fixture
def compiled(tmp_path):
    return _compile(tmp_path)


@pytest.fixture
def bundle(tmp_path, compiled):
    source, artifacts = compiled
    return Path(_export(tmp_path, source, artifacts)["bundle"])


def _json(path):
    return json.loads(path.read_bytes())


def _write_json(path, value):
    path.write_bytes(canonical_json(value) + b"\n")


def _rehash(bundle):
    manifest = _json(bundle / "manifest.json")
    refreshed = legal_okf._bundle_manifest(
        bundle, manifest["canonical_corpus_sha256"], manifest["canonical_manifest_sha256"],
    )
    _write_json(bundle / "manifest.json", refreshed)


def _bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def _error(code, action):
    with pytest.raises(LegalOKFError) as caught:
        action()
    assert str(caught.value) == "JLEGAL_OKF_" + code
    return caught.value


def _counts(document):
    return {
        "ruleset": document["ruleset"],
        "ruleset_provisional": True,
        "definitions": len(document["definitions"]),
        **{status: sum(row["status"] == status for row in document["references"])
           for status in ("resolved", "external", "unresolved")},
    }


def test_bundle_contains_exact_canonical_relations_and_counts(tmp_path, compiled, bundle):
    source, artifacts = compiled
    raw = (bundle / "derived/relations.json").read_bytes()
    document = parse_relations(raw)
    admitted = egov.admit_egov_xml(source, law_id=LAW_ID)
    expected = build_relations(
        admitted.law, read_jsonl(artifacts["corpus"]),
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        corpus_sha256=hashlib.sha256(Path(artifacts["corpus"]).read_bytes()).hexdigest(),
    )
    assert document == expected
    assert raw == relations_bytes(expected) == canonical_json(expected) + b"\n"
    assert [row["scope"] for row in document["definitions"]] == [{"kind": "law"}] * 3
    assert "ruleset_provisional" not in document
    assert len(document["diagnostics"]) == 1
    counts = _counts(document)
    assert counts == COUNTS
    validated_counts = validate_okf(bundle)["relations"]
    assert validated_counts == counts
    assert validated_counts["ruleset_provisional"] is True
    assert validate_okf(bundle, verify_source=True)["relations"] == counts
    second_root = tmp_path / "second"
    second_source, second_artifacts = _compile(second_root)
    second = _export(second_root, second_source, second_artifacts)
    assert second["relations"] == counts
    assert second["relations"]["ruleset_provisional"] is True
    assert _bytes(bundle) == _bytes(Path(second["bundle"]))
    manifest = _json(bundle / "manifest.json")
    assert {"path": "derived/relations.json", "sha256": hashlib.sha256(raw).hexdigest()} in manifest["files"]
    assert "derived/relations.json" in (bundle / "index.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("envelope", [False, True])
def test_bytes_admission_preserves_law_identity_and_relations(tmp_path, envelope):
    xml = (f"<law_data_response><law_info><law_id>{LAW_ID}</law_id></law_info>"
           f"<law_full_text>{LAW_XML}</law_full_text></law_data_response>") if envelope else LAW_XML
    source, compiled = _compile(tmp_path, xml=xml)
    result = _export(tmp_path, source, compiled)
    raw = source.read_bytes()
    admitted = egov.admit_egov_xml_bytes(raw, law_id=LAW_ID)
    assert admitted.raw == raw
    assert admitted.official_law_id == LAW_ID
    assert admitted.source_sha256 == hashlib.sha256(raw).hexdigest()
    assert result["relations"] == COUNTS
    assert validate_okf(result["bundle"])["relations"] == COUNTS


def _mutate(document, case):
    if case == "term":
        document["definitions"][0]["defined_term"] = "別語"
    elif case == "target":
        reference = next(row for row in document["references"] if row["status"] == "resolved")
        replacement = next(dict(row["source"]) for row in document["definitions"]
                           if row["source"] not in reference["targets"])
        assert replacement != reference["targets"][0]
        reference["targets"][0] = replacement
    elif case == "citation-title-position":
        reference = next(row for row in document["references"] if row["status"] == "external")
        reference["citation"]["title_start"] = 1
    elif case == "end-article":
        reference = next(row for row in document["references"] if row["rule_id"] == "X2")
        reference["citation"]["end_article"] = 6
    elif case == "ruleset":
        document["ruleset"] = "2-dev"
    elif case == "evidence-start":
        document["definitions"][0]["evidence"]["start"] = 1
    elif case == "ordering":
        references = document["references"]
        references[0], references[1] = references[1], references[0]
    elif case == "drop-enumerated-reference":
        index = next(index for index, row in enumerate(document["references"])
                     if row.get("citation", {}).get("article") == 4)
        del document["references"][index]
    elif case.startswith("scope-"):
        definition = document["definitions"][0]
        target = dict(definition["source"])
        scopes = {
            "scope-extra-key": {"kind": "law", "surface": "この法律"},
            "scope-unknown-kind": {"kind": "article"},
            "scope-unknown-reason": {"kind": "unresolved", "surface": "次章", "reason": "UNKNOWN"},
            "scope-empty-surface": {"kind": "unresolved", "surface": "", "reason": "SCOPE_UNAVAILABLE"},
        }
        if case == "scope-missing":
            del definition["scope"]
        elif case in scopes:
            definition["scope"] = scopes[case]
        else:
            definition["scope"] = {"kind": "node", "target": target}
            if case == "scope-node-missing-key":
                del target["locator"]
            else:
                changes = {
                    "scope-node-non-string": ("locator", 1),
                    "scope-target-unknown-node": ("node_id", "node_missing"),
                    "scope-target-wrong-locator": ("locator", "/law/other"),
                    "scope-target-wrong-version": ("version_id", "ver_other"),
                    "scope-target-foreign-law": ("law_id", "law_other"),
                }
                key, value = changes[case]
                target[key] = value
    else:
        raise AssertionError(case)


@pytest.mark.parametrize("case,code", [
    ("term", "RELATIONS_TAMPERED"), ("target", "RELATIONS_TAMPERED"),
    ("citation-title-position", "RELATIONS_TAMPERED"), ("end-article", "RELATIONS_TAMPERED"),
    ("ruleset", "RELATIONS_SHAPE"), ("evidence-start", "RELATIONS_TAMPERED"),
    ("ordering", "RELATIONS_SHAPE"), ("drop-enumerated-reference", "RELATIONS_TAMPERED"),
    ("scope-missing", "RELATIONS_SHAPE"),
    ("scope-extra-key", "RELATIONS_SHAPE"),
    ("scope-unknown-kind", "RELATIONS_SHAPE"),
    ("scope-unknown-reason", "RELATIONS_SHAPE"),
    ("scope-empty-surface", "RELATIONS_SHAPE"),
    ("scope-node-missing-key", "RELATIONS_SHAPE"),
    ("scope-node-non-string", "RELATIONS_SHAPE"),
    ("scope-target-unknown-node", "RELATIONS_TAMPERED"),
    ("scope-target-wrong-locator", "RELATIONS_TAMPERED"),
    ("scope-target-wrong-version", "RELATIONS_TAMPERED"),
    ("scope-target-foreign-law", "RELATIONS_TAMPERED"),
])
def test_rehashed_relation_changes_are_rejected(bundle, case, code):
    path = bundle / "derived/relations.json"
    document = _json(path)
    _mutate(document, case)
    _write_json(path, document)
    _rehash(bundle)
    if case.startswith("scope-"):
        if code == "RELATIONS_SHAPE":
            with pytest.raises(RelationsError, match="^JLEGAL_RELATIONS_SHAPE$"):
                parse_relations(path.read_bytes())
        else:
            assert parse_relations(path.read_bytes()) == document
    error = _error(code, lambda: validate_okf(bundle))
    if code == "RELATIONS_TAMPERED":
        assert error.__cause__ is None
    else:
        assert isinstance(error.__cause__, RelationsError)


def test_missing_relations_is_a_file_set_error(bundle):
    (bundle / "derived/relations.json").unlink()
    _rehash(bundle)
    _error("FILE_SET", lambda: validate_okf(bundle))


def test_rehashed_source_tamper_is_rejected(bundle):
    path = bundle / "references/source.xml"
    path.write_bytes(path.read_bytes().replace("通常の規定".encode(), "別の規定".encode()))
    _rehash(bundle)
    _error("SOURCE_TAMPERED", lambda: validate_okf(bundle))


@pytest.mark.parametrize("case,code", [
    ("ledger-only", "RELATIONS_SOURCE_UNSUPPORTED"),
    ("neither", "RELATIONS_SOURCE_REQUIRED"), ("both", "FILE_SET"),
])
def test_relations_require_exactly_one_embedded_xml_source(bundle, case, code):
    if case != "both":
        (bundle / "references/source.xml").unlink()
    if case != "neither":
        nodes = read_jsonl(bundle / "canonical/corpus.jsonl")
        unique = {(node.source.uri, node.source.sha256, node.source.adapter, node.source.source_key)
                  for node in nodes}
        ledger = {"schema": "jlegal-source-references/v1", "sources": [
            {"uri": uri, "sha256": sha, "adapter": adapter, "source_key": source_key}
            for uri, sha, adapter, source_key in sorted(unique)
        ]}
        _write_json(bundle / "references/source-reference.json", ledger)
    _rehash(bundle)
    _error(code, lambda: validate_okf(bundle))


def test_embedded_source_symlink_is_refused(bundle, tmp_path):
    source = bundle / "references/source.xml"
    target = tmp_path / "same-source.xml"
    target.write_bytes(source.read_bytes())
    source.unlink()
    source.symlink_to(target)
    _error("SOURCE_UNAVAILABLE", lambda: validate_okf(bundle))


def test_embedded_references_directory_symlink_is_refused(bundle, tmp_path, monkeypatch):
    outside = tmp_path / "outside-references"
    shutil.copytree(bundle / "references", outside)
    shutil.rmtree(bundle / "references")
    (bundle / "references").symlink_to(outside, target_is_directory=True)

    def forbidden_read(*args, **kwargs):
        pytest.fail("a linked references directory must be refused before any read")

    monkeypatch.setattr(legal_okf, "read_xml_bytes", forbidden_read)
    _error("SOURCE_UNAVAILABLE", lambda: validate_okf(bundle))


def test_source_size_is_checked_before_bundle_hashing(bundle, monkeypatch):
    source = bundle / "references/source.xml"
    monkeypatch.setattr(legal_okf, "MAX_EGOV_XML_BYTES", source.stat().st_size - 1)

    def forbidden_digest(raw):
        pytest.fail("oversized source must be rejected before bundle hashing")

    monkeypatch.setattr(legal_okf, "_digest", forbidden_digest)

    def forbidden_read(*args, **kwargs):
        pytest.fail("oversized source must be rejected by lstat before any read")

    monkeypatch.setattr(legal_okf, "read_xml_bytes", forbidden_read)
    _error("SOURCE_TOO_LARGE", lambda: validate_okf(bundle))


def _compile_dtd(tmp_path, monkeypatch, *, export=False):
    # Create internally consistent malicious artifacts by allowing the inert
    # declaration only during fixture creation. Normal admission is restored
    # before exercising the export/validation boundary under test.
    with monkeypatch.context() as patch:
        patch.setattr(egov, "_safe_fromstring", ET.fromstring)
        source, compiled = _compile(tmp_path, xml="<!DOCTYPE Law>" + LAW_XML)
        if export:
            return Path(_export(tmp_path, source, compiled)["bundle"])
    return source, compiled


def test_dtd_with_consistent_bundle_hashes_is_not_admitted(tmp_path, monkeypatch):
    bundle = _compile_dtd(tmp_path, monkeypatch, export=True)
    manifest = _json(bundle / "manifest.json")
    for entry in manifest["files"]:
        assert hashlib.sha256((bundle / entry["path"]).read_bytes()).hexdigest() == entry["sha256"]
    error = _error("SOURCE_ADMISSION", lambda: validate_okf(bundle))
    assert str(error.__cause__) == "EGOV_XML_DTD_OR_ENTITY_FORBIDDEN"


@pytest.mark.parametrize("case,code", [
    ("oversize", "SOURCE_TOO_LARGE"), ("dtd", "SOURCE_ADMISSION"),
    ("mismatch", "SOURCE_MISMATCH"), ("none", "SOURCE_REQUIRED"),
])
def test_export_refuses_unusable_source_without_publishing(tmp_path, monkeypatch, case, code):
    source, compiled = _compile_dtd(tmp_path, monkeypatch) if case == "dtd" else _compile(tmp_path)
    if case == "oversize":
        monkeypatch.setattr(legal_okf, "MAX_EGOV_XML_BYTES", source.stat().st_size - 1)
    elif case == "mismatch":
        source.write_bytes(source.read_bytes() + b"\n")
    elif case == "none":
        source = None
    _error(code, lambda: _export(tmp_path, source, compiled))
    assert not (tmp_path / "bundle").exists()
    assert list(tmp_path.glob("bundle.stage.*")) == []


@pytest.mark.parametrize("rights,schema", [(None, "jori-manifest/v5"), (RIGHTS, "jori-manifest/v6")])
def test_v3_bundle_preserves_canonical_schema_and_rights(tmp_path, rights, schema):
    source, compiled = _compile(tmp_path, rights=rights)
    result = _export(tmp_path, source, compiled)
    bundle = Path(result["bundle"])
    canonical = _json(bundle / "canonical/manifest.json")
    manifest = _json(bundle / "manifest.json")
    assert canonical["schema"] == schema
    assert manifest["schema"] == "jlegal-okf-bundle/v3"
    assert ("rights" in manifest) == (rights is not None)
    if rights is not None:
        assert manifest["rights"] == canonical["rights"] == rights
    assert validate_okf(bundle)["valid"] is True


@pytest.mark.parametrize("case,code", [
    ("v1", "MANIFEST_SHAPE"), ("v2", "MANIFEST_SHAPE"),
    ("null-rights", "MANIFEST_SHAPE"), ("unexpected-rights", "RIGHTS_MISMATCH"),
])
def test_bundle_rejects_old_schema_and_invalid_rights(bundle, case, code):
    path = bundle / "manifest.json"
    manifest = _json(path)
    if case in {"v1", "v2"}:
        manifest["schema"] = "jlegal-okf-bundle/" + case
    else:
        manifest["rights"] = None if case == "null-rights" else RIGHTS
    _write_json(path, manifest)
    _error(code, lambda: validate_okf(bundle))


@pytest.mark.parametrize("case", ["dropped", "changed"])
def test_v3_bundle_cannot_drop_or_change_canonical_rights(tmp_path, case):
    source, compiled = _compile(tmp_path, rights=RIGHTS)
    bundle = Path(_export(tmp_path, source, compiled)["bundle"])
    path = bundle / "manifest.json"
    manifest = _json(path)
    if case == "dropped":
        del manifest["rights"]
    else:
        manifest["rights"]["commercial_use_allowed"] = True
    _write_json(path, manifest)
    _error("RIGHTS_MISMATCH", lambda: validate_okf(bundle))


@pytest.mark.parametrize("operation", ["export", "validate"])
@pytest.mark.parametrize("function,code", [("parse_relations", "RELATIONS_SHAPE"), ("build_relations", "RELATIONS_BINDING")])
def test_relation_errors_preserve_the_cause(tmp_path, compiled, bundle, monkeypatch, operation, function, code):
    cause = RelationsError("JLEGAL_RELATIONS_SYNTHETIC_FAILURE")

    def fail(*args, **kwargs):
        raise cause

    monkeypatch.setattr(legal_okf, function, fail)
    source, artifacts = compiled
    action = (lambda: _export(tmp_path, source, artifacts, name="failed")) if operation == "export" else (lambda: validate_okf(bundle))
    assert _error(code, action).__cause__ is cause
    assert not (tmp_path / "failed").exists()


def test_default_validation_opens_embedded_xml_once(bundle, monkeypatch):
    source = bundle / "references/source.xml"
    original_os_open, original_io_open = os.open, io.open
    opened = []

    def record(original, path, *args, **kwargs):
        if not isinstance(path, int) and Path(path) == source:
            opened.append(Path(path))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", lambda path, *args, **kwargs: record(original_os_open, path, *args, **kwargs))
    monkeypatch.setattr(io, "open", lambda path, *args, **kwargs: record(original_io_open, path, *args, **kwargs))
    assert validate_okf(bundle, verify_source=False)["relations"] == COUNTS
    assert opened == [source]


def test_profile_literals_agree():
    assert legal_okf.PROFILE == pipeline.JLEGAL_PROFILE == egov.EGOV_ADMISSION_PROFILE == conformance.PROFILE == "J-LEGAL-OKF/0.4.0-draft"


@pytest.mark.skipif(sys.platform != "linux", reason="Linux resource-limit contract")
def test_isolated_export_preserves_nonzero_relation_counts_and_bundle_bytes(tmp_path, compiled):
    source, artifacts = compiled
    ordinary = _export(tmp_path, source, artifacts, name="ordinary")
    bundle = Path(ordinary["bundle"])
    result = isolated.export_isolated(
        artifacts["corpus"], artifacts["manifest"], tmp_path / "isolated", source=source,
        limits=ResourceLimits(cpu_seconds=5, wall_seconds=20, address_space_bytes=512 * 1024 * 1024),
    )
    counts = _counts(parse_relations((bundle / "derived/relations.json").read_bytes()))
    assert counts == COUNTS
    assert result["relations"] == counts
    assert {key: value for key, value in ordinary.items() if key != "bundle"} == {
        key: value for key, value in result.items() if key != "bundle"
    }
    assert ordinary["bundle"] == str(tmp_path / "ordinary")
    assert result["bundle"] == str(tmp_path / "isolated")
    assert all(result["relations"][key] > 0 for key in ("definitions", "resolved", "external", "unresolved"))
    assert _bytes(Path(result["bundle"])) == _bytes(bundle)


def test_cli_reports_relation_counts_and_rejects_rehashed_tamper(tmp_path, compiled, capsys):
    source, artifacts = compiled
    bundle = tmp_path / "cli-bundle"
    assert cli.main(["export-okf", "--corpus", artifacts["corpus"], "--manifest", artifacts["manifest"],
                     "--out-dir", str(bundle), "--source", str(source)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["relations"] == COUNTS
    assert cli.main(["validate-okf", str(bundle)]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["relations"] == COUNTS
    path = bundle / "derived/relations.json"
    document = _json(path)
    _mutate(document, "drop-enumerated-reference")
    _write_json(path, document)
    _rehash(bundle)
    assert cli.main(["validate-okf", str(bundle)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "JLEGAL_OKF_RELATIONS_TAMPERED" in captured.err
