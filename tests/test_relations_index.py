"""Canonical relations binding and strict parsing with invented source XML."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from jlegal_okf.assurance import conformance
from jlegal_okf.egov import admit_egov_xml, egov_xml_adapter
from jlegal_okf.errors import JLegalError
from jlegal_okf.legal_okf import export_okf, validate_okf
from jlegal_okf.model import NodeKind, canonical_json
from jlegal_okf.pipeline import compile_corpus, read_jsonl
from jlegal_okf.relations_index import (
    RELATIONS_SCHEMA,
    RULESET,
    RelationsError,
    build_relations,
    parse_relations,
    relations_bytes,
)


LAW_ID = "synthetic-relations-law"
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
<Sentence>この法律第一条の規定により申請する。</Sentence>
<Sentence>前条各項の規定を準用する。</Sentence>
<Sentence>乙法第三条及び第四条の規定により申請する。</Sentence>
<Sentence>乙法第三条から第五条まで。</Sentence>
<Sentence>前各条の規定による。</Sentence>
</ParagraphSentence></Paragraph></Article>
</Chapter></MainProvision></LawBody></Law>"""

# Hand-written locators are independent of the implementation's path walk.
A1 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1"
A1P1 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1"
I1 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1/item/item-1"
I2 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1/item/item-2"
I3 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1/item/item-3"
A2P1 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-2/paragraph/paragraph-1"
A2P2 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-2/paragraph/paragraph-2"
A3P1 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-3/paragraph/paragraph-1"

SCOPE_XML = """<Law LawType="Act"><LawNum>令和元年法律第一号</LawNum><LawBody>
<LawTitle>甲法</LawTitle><MainProvision><Chapter Num="1"><ChapterTitle>第一章</ChapterTitle>
<Article Num="1"><ArticleTitle>第一条</ArticleTitle><Paragraph Num="1"><ParagraphNum>１</ParagraphNum>
<ParagraphSentence>
<Sentence>処理（以下「作業」という。）を行う。</Sentence>
<Sentence>資料（以下この章において単に「記録」という。）を残す。</Sentence>
<Sentence>この法律において「申出」とは、通知（口頭を含む。）をいう。</Sentence>
<Sentence>この項において、「資料」とは、記録（控えを含む。）をいう。</Sentence>
<Sentence>次条において「予定」とは、将来の作業をいう。</Sentence>
<Sentence>この節において「案内」とは、手続を知らせる行為をいう。</Sentence>
</ParagraphSentence>
<Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Sentence>各区分を定める。</Sentence></ItemSentence>
<Subitem1 Num="1"><Subitem1Title>イ</Subitem1Title><Subitem1Sentence><Sentence>窓口（申請を受ける場所をいう。）</Sentence></Subitem1Sentence></Subitem1>
<Subitem1 Num="2"><Subitem1Title>ロ</Subitem1Title><Subitem1Sentence><Sentence>担当（申請を扱う者をいう。以下同じ。）</Sentence></Subitem1Sentence></Subitem1>
<Subitem1 Num="3"><Subitem1Title>ハ</Subitem1Title><Subitem1Sentence><Sentence>受付（申請を受ける行為をいう。以下この条において同じ。）</Sentence></Subitem1Sentence></Subitem1>
</Item></Paragraph></Article></Chapter></MainProvision></LawBody></Law>"""
CHAPTER = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1"
SUBITEM1 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1/item/item-1/subitem/subitem-1"
SUBITEM2 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1/item/item-1/subitem/subitem-2"
SUBITEM3 = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1/item/item-1/subitem/subitem-3"


def _compile(tmp_path, xml=LAW_XML, *, stem="bare"):
    source = tmp_path / f"{stem}.xml"
    source.write_bytes(xml.encode("utf-8"))
    compiled = compile_corpus(
        source,
        adapter="egov_xml",
        out_dir=tmp_path / f"{stem}-corpus",
        corpus_id="synthetic-relations",
        mapping={"law_id": LAW_ID},
    )
    corpus = Path(compiled["corpus"])
    nodes = read_jsonl(corpus)
    law = admit_egov_xml(source, law_id=LAW_ID).law
    digests = {
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "corpus_sha256": hashlib.sha256(corpus.read_bytes()).hexdigest(),
    }
    return source, law, nodes, digests


@pytest.fixture
def compiled(tmp_path):
    return _compile(tmp_path)


def _binding(nodes, locator):
    matches = [node for node in nodes if node.locator == locator]
    assert len(matches) == 1
    node = matches[0]
    return {
        "law_id": node.law_id,
        "node_id": node.node_id,
        "version_id": node.version_id,
        "locator": locator,
    }


def _document(compiled):
    _, law, nodes, digests = compiled
    return build_relations(law, nodes, **digests)


def _expected(nodes, digests):
    return {
        "schema": "jlegal-relations/v1",
        "ruleset": "1-dev",
        **digests,
        "definitions": [
            {"rule_id": "D1", "source": _binding(nodes, I1), "defined_term": "処分",
             "evidence": {"path": [1, 1, 0, 1, 1, 2, 1, 0, 0], "start": 0, "end": 2},
             "scope": {"kind": "law"}},
            {"rule_id": "D1", "source": _binding(nodes, I2), "defined_term": "申請",
             "evidence": {"path": [1, 1, 0, 1, 1, 3, 1, 0, 0], "start": 0, "end": 2},
             "scope": {"kind": "law"}},
            {"rule_id": "D2", "source": _binding(nodes, A2P1), "defined_term": "手続",
             "evidence": {"path": [1, 1, 0, 2, 1, 1, 0], "start": 9, "end": 11},
             "scope": {"kind": "law"}},
        ],
        "references": [
            {"rule_id": "R2", "source": _binding(nodes, A1P1), "surface": "次の各号",
             "evidence": {"path": [1, 1, 0, 1, 1, 1, 0], "start": 9, "end": 13},
             "status": "resolved", "targets": [_binding(nodes, I1), _binding(nodes, I2), _binding(nodes, I3)]},
            {"rule_id": "R2", "source": _binding(nodes, A1P1), "surface": "当該各号",
             "evidence": {"path": [1, 1, 0, 1, 1, 1, 0], "start": 24, "end": 28},
             "status": "resolved", "targets": [_binding(nodes, I1), _binding(nodes, I2), _binding(nodes, I3)]},
            {"rule_id": "R1", "source": _binding(nodes, A3P1), "surface": "この法律第一条",
             "evidence": {"path": [1, 1, 0, 3, 1, 1, 0], "start": 0, "end": 7},
             "status": "resolved", "targets": [_binding(nodes, A1)]},
            {"rule_id": "R2", "source": _binding(nodes, A3P1), "surface": "前条各項",
             "evidence": {"path": [1, 1, 0, 3, 1, 1, 1], "start": 0, "end": 4},
             "status": "resolved", "targets": [_binding(nodes, A2P1), _binding(nodes, A2P2)]},
            {"rule_id": "X1", "source": _binding(nodes, A3P1), "surface": "第三条",
             "evidence": {"path": [1, 1, 0, 3, 1, 1, 2], "start": 2, "end": 5},
             "status": "external", "citation": {"law_title": "乙法", "title_start": 0, "title_end": 2, "article": 3, "branch": []}},
            {"rule_id": "X1", "source": _binding(nodes, A3P1), "surface": "第四条",
             "evidence": {"path": [1, 1, 0, 3, 1, 1, 2], "start": 7, "end": 10},
             "status": "external", "citation": {"law_title": "乙法", "title_start": 0, "title_end": 2, "article": 4, "branch": []}},
            {"rule_id": "X2", "source": _binding(nodes, A3P1), "surface": "第三条から第五条まで",
             "evidence": {"path": [1, 1, 0, 3, 1, 1, 3], "start": 2, "end": 12},
             "status": "external", "citation": {"law_title": "乙法", "title_start": 0, "title_end": 2, "article": 3, "branch": [], "end_article": 5, "end_branch": []}},
            {"rule_id": "U2", "source": _binding(nodes, A3P1), "surface": "前各条",
             "evidence": {"path": [1, 1, 0, 3, 1, 1, 4], "start": 0, "end": 3},
             "status": "unresolved", "reason": "UNSUPPORTED_FORM"},
        ],
        "diagnostics": [
            {"rule_id": "D1", "source": _binding(nodes, I3), "reason": "COLUMN_SHAPE",
             "evidence": {"path": [1, 1, 0, 1, 1, 4]}},
        ],
    }


def test_build_binds_every_record_to_compiled_corpus(compiled):
    source, _, nodes, digests = compiled
    assert RELATIONS_SCHEMA == "jlegal-relations/v1"
    assert RULESET == "1-dev"
    assert _document(compiled) == _expected(nodes, digests)
    raw_versions = {node.locator: node.version_id for node in egov_xml_adapter(source, {"law_id": LAW_ID}).nodes}
    assert all(node.version_id != raw_versions[node.locator] for node in nodes)


def test_scope_definitions_bind_roundtrip_and_export(tmp_path):
    compiled = _compile(tmp_path, SCOPE_XML, stem="scopes")
    source, _, nodes, digests = compiled
    document = _document(compiled)
    expected = [
        {"rule_id": "D3", "source": _binding(nodes, A1P1), "defined_term": "作業",
         "evidence": {"path": [1, 1, 0, 1, 1, 1, 0], "start": 6, "end": 8},
         "scope": {"kind": "law"}},
        {"rule_id": "D3", "source": _binding(nodes, A1P1), "defined_term": "記録",
         "evidence": {"path": [1, 1, 0, 1, 1, 1, 1], "start": 15, "end": 17},
         "scope": {"kind": "node", "target": _binding(nodes, CHAPTER)}},
        {"rule_id": "D5", "source": _binding(nodes, A1P1), "defined_term": "申出",
         "evidence": {"path": [1, 1, 0, 1, 1, 1, 2], "start": 9, "end": 11},
         "scope": {"kind": "law"}},
        {"rule_id": "D5", "source": _binding(nodes, A1P1), "defined_term": "資料",
         "evidence": {"path": [1, 1, 0, 1, 1, 1, 3], "start": 9, "end": 11},
         "scope": {"kind": "node", "target": _binding(nodes, A1P1)}},
        {"rule_id": "D5", "source": _binding(nodes, A1P1), "defined_term": "予定",
         "evidence": {"path": [1, 1, 0, 1, 1, 1, 4], "start": 7, "end": 9},
         "scope": {"kind": "unresolved", "surface": "次条", "reason": "SCOPE_UNSUPPORTED"}},
        {"rule_id": "D5", "source": _binding(nodes, A1P1), "defined_term": "案内",
         "evidence": {"path": [1, 1, 0, 1, 1, 1, 5], "start": 8, "end": 10},
         "scope": {"kind": "unresolved", "surface": "この節", "reason": "SCOPE_UNAVAILABLE"}},
        {"rule_id": "D4", "source": _binding(nodes, SUBITEM1), "defined_term": "窓口",
         "evidence": {"path": [1, 1, 0, 1, 1, 2, 2, 1, 0], "start": 0, "end": 2},
         "scope": {"kind": "node", "target": _binding(nodes, SUBITEM1)}},
        {"rule_id": "D4", "source": _binding(nodes, SUBITEM2), "defined_term": "担当",
         "evidence": {"path": [1, 1, 0, 1, 1, 2, 3, 1, 0], "start": 0, "end": 2},
         "scope": {"kind": "law"}},
        {"rule_id": "D4", "source": _binding(nodes, SUBITEM3), "defined_term": "受付",
         "evidence": {"path": [1, 1, 0, 1, 1, 2, 4, 1, 0], "start": 0, "end": 2},
         "scope": {"kind": "node", "target": _binding(nodes, A1)}},
    ]
    assert document["definitions"] == expected
    assert parse_relations(relations_bytes(document)) == document
    artifacts = tmp_path / "scopes-corpus"
    bundle = Path(export_okf(
        artifacts / "corpus.jsonl", artifacts / "manifest.json", tmp_path / "scopes-bundle",
        source=source,
    )["bundle"])
    relations = bundle / "derived/relations.json"
    assert parse_relations(relations.read_bytes()) == document
    assert validate_okf(bundle)["relations"]["definitions"] == 9
    _assert_bundle_conformance(tmp_path, source, nodes, digests, artifacts, bundle)


def _assert_bundle_conformance(tmp_path, source, nodes, digests, artifacts, bundle):
    # The definition oracle above is handwritten; the temporary catalog needs
    # the compiled node metadata to check the rest of the exported bundle.
    records = [node.to_dict() for node in nodes]
    locators = {node["node_id"]: node["locator"] for node in records}
    oracle = {
        key: records[0][key]
        for key in ("jurisdiction", "authority", "law_number_key", "source_law_key", "temporal")
    }
    oracle["nodes"] = [
        {
            **{key: node[key] for key in ("locator", "kind", "depth", "ordinal", "branch", "heading", "label", "text", "attributes")},
            "parent_locator": locators.get(node["parent_id"]),
        }
        for node in records
    ]
    oracle_raw = canonical_json(oracle) + b"\n"
    (tmp_path / "scope-expected.json").write_bytes(oracle_raw)
    manifest = json.loads((artifacts / "manifest.json").read_bytes())
    case = {
        "id": "scopes", "method": "artifact", "source": source.name,
        "source_sha256": digests["source_sha256"], "official_law_id": LAW_ID,
        "corpus_id": manifest["corpus_id"], "converted_at": manifest["converted_at"],
        "expected": "scope-expected.json", "expected_sha256": hashlib.sha256(oracle_raw).hexdigest(),
    }
    catalog = {
        "schema": "jlegal-conformance-catalog/v1", "requirements": "scope-requirements.json",
        "cases": [case],
    }
    submission = {
        "schema": "jlegal-conformance-submission/v1",
        "cases": [{
            "id": "scopes", "source": source.name, "source_sha256": digests["source_sha256"],
            "official_law_id": LAW_ID, "outcome": "artifacts", "bundle": bundle.name,
        }],
    }
    for name, value in (
        ("scope-requirements.json", {"schema": "jlegal-conformance-requirements/v1", "requirements": []}),
        ("scope-catalog.json", catalog), ("scope-submission.json", submission),
    ):
        (tmp_path / name).write_bytes(canonical_json(value) + b"\n")
    result = conformance.check_submission(
        tmp_path / "scope-catalog.json", tmp_path / "scope-submission.json", tmp_path / "scope-report",
    )
    assert result["passed"]
    assert result["errors"] == []
    assert all(layer["codes"] == [] for layer in result["cases"][0]["layers"].values())


def test_adapter_preserves_depth_first_locator_sequence(compiled):
    source, _, _, _ = compiled
    adapted = egov_xml_adapter(source, {"law_id": LAW_ID})
    assert [node.locator for node in adapted.nodes] == [
        "/law/root",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1/item/item-1",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1/item/item-2",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-1/item/item-3",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-2",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-2/paragraph/paragraph-1",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-2/paragraph/paragraph-2",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-3",
        "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-3/paragraph/paragraph-1",
    ]


def _identities(doc):
    for section in ("definitions", "references", "diagnostics"):
        for record in doc[section]:
            yield record["source"]
            yield from record.get("targets", [])


def test_envelope_binding_uses_its_own_compiled_versions(compiled, tmp_path):
    envelope = f"<law_data_response><law_info><law_id>{LAW_ID}</law_id></law_info><law_full_text>{LAW_XML}</law_full_text></law_data_response>"
    wrapped = _compile(tmp_path, envelope, stem="envelope")
    bare_doc, wrapped_doc = _document(compiled), _document(wrapped)
    assert wrapped_doc == _expected(wrapped[2], wrapped[3])
    bare_nodes = {node.locator: node for node in compiled[2]}
    wrapped_nodes = {node.locator: node for node in wrapped[2]}
    assert bare_nodes.keys() == wrapped_nodes.keys()
    for locator, before in bare_nodes.items():
        after = wrapped_nodes[locator]
        assert (before.law_id, before.node_id, before.locator) == (after.law_id, after.node_id, after.locator)
        assert before.version_id != after.version_id
    for before, after in zip(_identities(bare_doc), _identities(wrapped_doc), strict=True):
        assert before["version_id"] == bare_nodes[before["locator"]].version_id
        assert after["version_id"] == wrapped_nodes[after["locator"]].version_id
        assert before.pop("version_id") != after.pop("version_id")
        assert before == after
    assert bare_doc.pop("source_sha256") != wrapped_doc.pop("source_sha256")
    assert bare_doc.pop("corpus_sha256") != wrapped_doc.pop("corpus_sha256")
    assert bare_doc == wrapped_doc


def test_build_is_deterministic_pure_and_roundtrips(compiled):
    _, law, nodes, digests = compiled
    xml_before = ET.tostring(law)
    nodes_before = [deepcopy(node.to_dict()) for node in nodes]
    doc = build_relations(law, nodes, **digests)
    assert build_relations(law, nodes, **digests) == doc
    assert build_relations(deepcopy(law), list(reversed(nodes)), **digests) == doc
    assert ET.tostring(law) == xml_before
    assert [node.to_dict() for node in nodes] == nodes_before
    saved = deepcopy(doc)
    raw = relations_bytes(doc)
    assert relations_bytes(build_relations(law, nodes, **digests)) == raw
    assert raw == canonical_json(doc) + b"\n"
    assert relations_bytes(parse_relations(raw)) == raw
    assert parse_relations(raw) == doc
    assert doc == saved


def test_namespaced_law_ignores_retained_comments_and_processing_instructions(tmp_path):
    xml = LAW_XML.replace('<Law LawType="Act">', '<Law xmlns="urn:synthetic:relations" LawType="Act">')
    xml = xml.replace("<ChapterTitle>", "<!--structure--><?synthetic check?><ChapterTitle>")
    xml = xml.replace("この法律第一条", "この法律<!--inline--><?synthetic inline?>第一条")
    compiled = _compile(tmp_path, xml, stem="namespaced")
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    retained_law = ET.fromstring(xml, parser=parser)
    assert any(not isinstance(element.tag, str) for element in retained_law.iter())
    doc = build_relations(retained_law, compiled[2], **compiled[3])
    assert doc == _expected(compiled[2], compiled[3])
    assert doc == _document(compiled)


def test_empty_extraction_keeps_required_arrays(tmp_path):
    xml = '<Law LawType="Act"><LawBody><LawTitle>甲法</LawTitle><MainProvision><Article Num="1"><ArticleTitle>第一条</ArticleTitle><Paragraph Num="1"><ParagraphNum>１</ParagraphNum><ParagraphSentence><Sentence>通常の規定。</Sentence></ParagraphSentence></Paragraph></Article></MainProvision></LawBody></Law>'
    compiled = _compile(tmp_path, xml, stem="empty")
    doc = _document(compiled)
    assert doc == {"schema": "jlegal-relations/v1", "ruleset": "1-dev", **compiled[3], "definitions": [], "references": [], "diagnostics": []}
    assert parse_relations(relations_bytes(doc)) == doc


def _binding_error(compiled, nodes, code, *, law=None):
    _, original_law, _, digests = compiled
    with pytest.raises(RelationsError) as caught:
        build_relations(original_law if law is None else law, nodes, **digests)
    assert isinstance(caught.value, JLegalError)
    assert str(caught.value) == code


def test_binding_rejects_missing_node(compiled):
    nodes = [node for node in compiled[2] if node.kind is not NodeKind.CHAPTER]
    _binding_error(compiled, nodes, "JLEGAL_RELATIONS_BINDING_UNMATCHED")


def test_binding_rejects_extra_node(compiled):
    nodes = compiled[2]
    extra = replace(nodes[0], locator="/law/root/article/article-99", kind=NodeKind.ARTICLE)
    _binding_error(compiled, [*nodes, extra], "JLEGAL_RELATIONS_BINDING_UNMATCHED")


def test_binding_rejects_other_law(compiled):
    nodes = list(compiled[2])
    nodes[-1] = replace(nodes[-1], source_law_key="synthetic-other-law")
    _binding_error(compiled, nodes, "JLEGAL_RELATIONS_BINDING_LAW")


def test_binding_rejects_duplicate_locator(compiled):
    nodes = compiled[2]
    _binding_error(compiled, [*nodes, deepcopy(nodes[-1])], "JLEGAL_RELATIONS_BINDING_DUPLICATE")


def test_binding_rejects_changed_kind(compiled):
    nodes = list(compiled[2])
    index = next(index for index, node in enumerate(nodes) if node.locator == A3P1)
    nodes[index] = replace(nodes[index], kind=NodeKind.ARTICLE)
    _binding_error(compiled, nodes, "JLEGAL_RELATIONS_BINDING_IDENTITY")


def test_binding_rejects_changed_parent(compiled):
    nodes = list(compiled[2])
    index = next(index for index, node in enumerate(nodes) if node.locator == A3P1)
    nodes[index] = replace(nodes[index], parent_id=None)
    _binding_error(compiled, nodes, "JLEGAL_RELATIONS_BINDING_IDENTITY")


def test_binding_rejects_changed_node_id(compiled):
    nodes = deepcopy(compiled[2])
    node = next(node for node in nodes if node.locator == A3P1)
    object.__setattr__(node, "node_id", "node_changed")
    _binding_error(compiled, nodes, "JLEGAL_RELATIONS_BINDING_IDENTITY")


def test_binding_rejects_two_law_bodies(compiled):
    law = deepcopy(compiled[1])
    law.append(deepcopy(law.find("LawBody")))
    _binding_error(compiled, compiled[2], "JLEGAL_RELATIONS_BINDING_LAW", law=law)


@pytest.mark.parametrize("case", ["spacing", "missing-lf", "duplicate-key", "non-utf8", "non-json", "extra-lf", "duplicate-nested-key"])
def test_parse_rejects_noncanonical_bytes(compiled, case):
    doc = _document(compiled)
    if case == "spacing":
        raw = json.dumps(doc, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n"
    elif case == "missing-lf":
        raw = canonical_json(doc)
    elif case == "duplicate-key":
        raw = b'{"schema":"jlegal-relations/v1",' + canonical_json(doc)[1:] + b"\n"
    elif case == "non-utf8":
        raw = b"\xff\n"
    elif case == "non-json":
        raw = b"not json\n"
    elif case == "extra-lf":
        raw = canonical_json(doc) + b"\n\n"
    else:
        raw = (canonical_json(doc) + b"\n").replace(b'"evidence":{"end":', b'"evidence":{"start":0,"end":', 1)
    with pytest.raises(RelationsError) as caught:
        parse_relations(raw)
    assert str(caught.value) == "JLEGAL_RELATIONS_BYTES"


@pytest.mark.parametrize(("key", "value"), [("schema", "jlegal-relations/v2"), ("ruleset", "1")])
def test_parse_rejects_unknown_versions(compiled, key, value):
    doc = _document(compiled)
    doc[key] = value
    with pytest.raises(RelationsError) as caught:
        parse_relations(canonical_json(doc) + b"\n")
    assert str(caught.value) == "JLEGAL_RELATIONS_VERSION"


def test_parse_accepts_optional_passages_and_resolved_r3(compiled):
    doc = _document(compiled)
    doc["references"][2]["rule_id"] = "R3"
    doc["references"][2]["targets"][0]["passages"] = [[1, 1, 0, 1, 1, 1, 0]]
    assert parse_relations(canonical_json(doc) + b"\n") == doc


SHAPE_CASES = [
    ("null-root", "set", (), None),
    ("null-array", "set", ("definitions",), None),
    ("unknown-root-key", "set", ("extra",), []),
    ("missing-root-key", "delete", ("diagnostics",), None),
    ("missing-schema", "delete", ("schema",), None),
    ("bool-offset", "set", ("references", 2, "evidence", "start"), False),
    ("bool-path", "set", ("references", 2, "evidence", "path", 0), True),
    ("negative-offset", "set", ("references", 2, "evidence", "start"), -1),
    ("zero-width-evidence", "set", ("references", 2, "evidence", "start"), 7),
    ("uppercase-source-digest", "set", ("source_sha256",), "A" * 64),
    ("uppercase-corpus-digest", "set", ("corpus_sha256",), "F" * 64),
    ("unknown-definition-rule", "set", ("definitions", 0, "rule_id"), "D9"),
    ("missing-definition-scope", "delete", ("definitions", 0, "scope"), None),
    ("null-definition-scope", "set", ("definitions", 0, "scope"), None),
    ("missing-scope-kind", "set", ("definitions", 0, "scope"), {}),
    ("unknown-scope-kind", "set", ("definitions", 0, "scope"), {"kind": "future"}),
    ("law-scope-extra-key", "set", ("definitions", 0, "scope"), {"kind": "law", "target": None}),
    ("node-scope-missing-target", "set", ("definitions", 0, "scope"), {"kind": "node"}),
    ("node-scope-null-target", "set", ("definitions", 0, "scope"), {"kind": "node", "target": None}),
    ("node-scope-missing-identifier", "set", ("definitions", 0, "scope"),
     {"kind": "node", "target": {"law_id": "law", "node_id": "node", "locator": "/law/root"}}),
    ("node-scope-empty-identifier", "set", ("definitions", 0, "scope"),
     {"kind": "node", "target": {"law_id": "law", "node_id": "node", "version_id": "", "locator": "/law/root"}}),
    ("node-scope-nonstring-identifier", "set", ("definitions", 0, "scope"),
     {"kind": "node", "target": {"law_id": "law", "node_id": "node", "version_id": False, "locator": "/law/root"}}),
    ("node-scope-passages", "set", ("definitions", 0, "scope"),
     {"kind": "node", "target": {"law_id": "law", "node_id": "node", "version_id": "version", "locator": "/law/root", "passages": [[1]]}}),
    ("node-scope-extra-key", "set", ("definitions", 0, "scope"),
     {"kind": "node", "target": {"law_id": "law", "node_id": "node", "version_id": "version", "locator": "/law/root"}, "surface": "この条"}),
    ("unresolved-scope-missing-surface", "set", ("definitions", 0, "scope"),
     {"kind": "unresolved", "reason": "SCOPE_UNSUPPORTED"}),
    ("unresolved-scope-empty-surface", "set", ("definitions", 0, "scope"),
     {"kind": "unresolved", "surface": "", "reason": "SCOPE_UNSUPPORTED"}),
    ("unresolved-scope-nonstring-surface", "set", ("definitions", 0, "scope"),
     {"kind": "unresolved", "surface": False, "reason": "SCOPE_UNSUPPORTED"}),
    ("unresolved-scope-missing-reason", "set", ("definitions", 0, "scope"),
     {"kind": "unresolved", "surface": "次条"}),
    ("unresolved-scope-unknown-reason", "set", ("definitions", 0, "scope"),
     {"kind": "unresolved", "surface": "次条", "reason": "UNKNOWN"}),
    ("unresolved-scope-extra-key", "set", ("definitions", 0, "scope"),
     {"kind": "unresolved", "surface": "次条", "reason": "SCOPE_UNSUPPORTED", "target": None}),
    ("unknown-reference-rule", "set", ("references", 2, "rule_id"), "R9"),
    ("unknown-reference-reason", "set", ("references",), "UNKNOWN"),
    ("unknown-diagnostic-reason", "set", ("diagnostics", 0, "reason"), "UNKNOWN"),
    ("resolved-u2", "set", ("references", 2, "rule_id"), "U2"),
    ("resolved-with-reason", "set", ("references", 2, "reason"), "NO_TARGET"),
    ("external-without-citation", "delete", ("references", 4, "citation"), None),
    ("x1-with-end-article", "set", ("references", 4, "citation", "end_article"), 5),
    ("x2-without-end-branch", "delete", ("references", 6, "citation", "end_branch"), None),
    ("title-overlaps-evidence", "set", ("references", 4, "citation", "title_end"), 3),
    ("empty-targets", "set", ("references", 2, "targets"), []),
    ("duplicate-target-node", "duplicate", ("references", 3, "targets"), None),
    ("empty-passages", "set", ("references", 2, "targets", 0, "passages"), []),
    ("swapped-reference-order", "swap", ("references",), None),
    ("duplicate-definition", "duplicate", ("definitions",), None),
    ("diagnostic-character-offset", "set", ("diagnostics", 0, "evidence", "start"), 0),
    ("article-too-large", "set", ("references", 4, "citation", "article"), 10000),
    ("bool-article", "set", ("references", 4, "citation", "article"), True),
    ("branch-zero", "set", ("references", 4, "citation", "branch"), [0]),
    ("null-optional-citation", "set", ("references", 4, "citation"), None),
    ("unknown-source-key", "set", ("references", 2, "source", "extra"), "x"),
    ("missing-source-node-id", "delete", ("references", 2, "source", "node_id"), None),
    ("empty-character-path", "set", ("references", 2, "evidence", "path"), []),
    ("empty-structural-path", "set", ("diagnostics", 0, "evidence", "path"), []),
]


@pytest.mark.parametrize(("case", "operation", "path", "value"), SHAPE_CASES, ids=[case[0] for case in SHAPE_CASES])
def test_parse_rejects_invalid_shape(compiled, case, operation, path, value):
    doc = _document(compiled)
    if case == "unknown-reference-reason":
        reference = next((row for row in doc["references"] if row["status"] == "unresolved"), None)
        assert reference is not None
        reference["reason"] = value
    elif not path:
        doc = value
    else:
        parent = doc
        for key in path[:-1]:
            parent = parent[key]
        key = path[-1]
        if operation == "set":
            parent[key] = value
        elif operation == "delete":
            del parent[key]
        elif operation == "duplicate":
            parent[key].insert(1, deepcopy(parent[key][0]))
        else:
            parent[key][0], parent[key][1] = parent[key][1], parent[key][0]
    with pytest.raises(RelationsError) as caught:
        parse_relations(canonical_json(doc) + b"\n")
    assert str(caught.value) == "JLEGAL_RELATIONS_SHAPE"
