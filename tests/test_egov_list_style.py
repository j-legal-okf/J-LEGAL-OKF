"""Offline preservation, rejection and replay of the bounded e-Gov extension."""

from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from pathlib import Path

import pytest

from jlegal_okf import cli, egov_structure, pipeline
from jlegal_okf.assurance.conformance import _frontmatter, _profile, _source_payload_matches
from jlegal_okf.egov import EgovAdmission, admit_egov_xml_bytes, egov_xml_adapter
from jlegal_okf.errors import AdapterError, JLegalError, ValidationError
from jlegal_okf.legal_okf import LegalOKFError, export_okf, validate_okf
from jlegal_okf.model import (
    LegalNode, NodeKind, canonical_json, canonical_jsonl, content_addressed_uri,
    version_identifier,
)
from jlegal_okf.pipeline import (
    canonical_projection_jsonl, compile_corpus, make_projection, read_jsonl,
    verify_canonical_artifacts, verify_manifest,
)


CATALOG = Path(__file__).resolve().parents[1] / "examples/conformance"
CASES = json.loads((CATALOG / "cases.json").read_bytes())
CASE = next(case for case in CASES["cases"] if case["id"] == "list-style")
SOURCE = CATALOG / CASE["source"]
XML = SOURCE.read_text(encoding="utf-8")
EXPECTED = json.loads((CATALOG / CASE["expected"]).read_bytes())
LAW_ID = "SyntheticSkyLog001"
LISTS = "@lists-v1"
FIGURES = "@figures-v1"
RIGHTS = {"source_license": "Synthetic", "bundle_license": None,
          "redistribution_allowed": False, "commercial_use_allowed": None}


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(path):
    return json.loads(path.read_bytes())


def _compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _snapshot(root):
    return {p.relative_to(root).as_posix(): _sha(p.read_bytes()) for p in root.rglob("*") if p.is_file()}


def _compile(root, source=SOURCE, rights=None):
    out = root / "corpus"
    compile_corpus(source, adapter="egov_xml", out_dir=out, corpus_id=CASE["corpus_id"],
                   mapping={"law_id": LAW_ID}, converted_at=CASE["converted_at"], rights=rights)
    return out


def _export(root, corpus, source=SOURCE):
    bundle = root / "bundle"
    export_okf(corpus / "corpus.jsonl", corpus / "manifest.json", bundle, source=source)
    return bundle


def _owner(nodes, key):
    owner, = [node for node in nodes if key in dict(node.attributes)]
    return owner


def _adapt(tmp_path, xml):
    path = tmp_path / "variant.xml"
    path.write_bytes(xml.encode())
    return egov_xml_adapter(path, {"law_id": LAW_ID}).nodes


def _envelope(xml):
    return (f"<law_data_response><law_info><law_id>{LAW_ID}</law_id></law_info>"
            "<law_full_text>" + xml[xml.index("<Law "):] + "</law_full_text></law_data_response>")


def _change(xml, old, new):
    assert old in xml
    return xml.replace(old, new, 1)


@pytest.mark.parametrize("wrapped", [False, True])
def test_source_positions_and_text_have_independent_fixed_expectations(tmp_path, wrapped):
    xml = _envelope(XML) if wrapped else XML
    admission = admit_egov_xml_bytes(xml.encode(), law_id=None if wrapped else LAW_ID)
    assert admission.official_law_id == LAW_ID
    nodes = _adapt(tmp_path, xml)
    assert len(nodes) == len(EXPECTED["nodes"]) == 8
    by_locator = {node.locator: node for node in nodes}
    for fixed in EXPECTED["nodes"]:
        node = by_locator[fixed["locator"]]
        assert node.text == fixed["text"]
        assert dict(node.attributes) == fixed["attributes"]
    paragraph = _owner(nodes, LISTS)
    groups = json.loads(dict(paragraph.attributes)[LISTS])
    # Slice the untrimmed paragraph using code point offsets. Empty sentences
    # and consecutive repeated words must retain their individual positions.
    assert [(path, mode, [[paragraph.text[a:b] for a, b in spans] for spans in columns])
            for path, mode, columns in groups] == [
        ([4], "Sentence", [[" 風🌱", "風"]]),
        ([4, 2], "Column", [["空そらへ", ""], ["H2O"]]),
        ([4, 2, 2], "Sentence", [["光光"]]),
        ([4, 2, 2, 2], "Column", [["日\r"]]),
        ([4, 3], "Sentence", [["霧"]]),
        ([5], "Sentence", [["晴　"]]),
    ]
    assert json.loads(dict(_owner(nodes, FIGURES).attributes)[FIGURES]) == [
        [[3, 2, 1], 3, "../sky.svg"], [[3, 2, 2], 3, "../sky.svg"],
        [[3, 2, 3], 4, "図?x=1&y=2"], [[4, 1, 1], 0, "雪.svg"],
    ]


def test_catalog_maps_each_new_rule_to_the_fixed_case():
    requirements = _json(CATALOG / CASES["requirements"])["requirements"]
    ids = {"JLEGAL-TEXT-PRESERVE-2", "JLEGAL-ATTR-LISTS-1", "JLEGAL-ATTR-FIGURES-1"}
    assert set(CASE["coverage"]) == ids
    assert {r["id"] for r in requirements if r["layer"] == "profile" and r["cases"] == ["list-style"]} == ids


def test_admission_preserves_six_argument_constructor_and_equality():
    checked = admit_egov_xml_bytes(SOURCE.read_bytes(), law_id=LAW_ID)
    legacy = EgovAdmission(checked.raw, checked.document, checked.law, checked.official_law_id,
                           checked.input_kind, checked.source_sha256)
    assert checked == legacy and hash(checked) == hash(legacy)
    assert checked.report(accepted=True, receipt_verified=False) == legacy.report(accepted=True, receipt_verified=False)


@pytest.mark.parametrize("rights,schema", [(None, "jori-manifest/v5"), (RIGHTS, "jori-manifest/v6")])
def test_repeated_source_projection_concepts_and_relations(tmp_path, rights, schema):
    snapshots = []
    for name in ("first", "second"):
        root = tmp_path / name
        corpus = _compile(root, rights=rights)
        manifest = verify_manifest(corpus / "corpus.jsonl", corpus / "manifest.json", verify_inputs=True, source=SOURCE)
        assert manifest["schema"] == schema
        bundle = _export(root, corpus)
        assert validate_okf(bundle, verify_source=True)["source_reverified"]
        outer = _json(bundle / "manifest.json")
        assert ("rights" in outer) == ("rights" in manifest) == (rights is not None)
        assert outer.get("rights") == manifest.get("rights") == rights
        assert (bundle / "references/source.xml").read_bytes() == SOURCE.read_bytes()
        artifacts = verify_canonical_artifacts(bundle / "canonical/corpus.jsonl")
        assert len(artifacts.nodes) == 8 and len(artifacts.projection) == 7
        assert _snapshot(corpus) == _snapshot(bundle / "canonical")
        if rights is None:
            assert {"canonical/" + k: v for k, v in _snapshot(corpus).items()} == CASE["jori_sha256"]
            assert _profile(bundle, EXPECTED, CASE)[0] == []
        projected = {row.version_id: row for row in artifacts.projection}
        for key in (LISTS, FIGURES):
            node = _owner(artifacts.nodes, key)
            row = projected[node.version_id]
            assert row.node_id == node.node_id and row.text == node.text
            assert "attributes" not in row.to_dict()
            concept = bundle / "source" / (row.version_id + ".md")
            front, body = _frontmatter(concept.read_bytes())
            assert front["x-jlegal-metadata"]["attributes"] == dict(node.attributes)
            assert _source_payload_matches(body, node.to_dict())
            for src in ("../sky.svg", "図?x=1&y=2", "雪.svg"):
                assert src not in body and src.encode() not in artifacts.projection_bytes
                assert src.encode() not in (bundle / "index.md").read_bytes()
        relations = _json(bundle / "derived/relations.json")
        assert relations["ruleset"] == "1-dev"
        assert relations["source_sha256"] == _sha(SOURCE.read_bytes())
        assert relations["corpus_sha256"] == _sha(artifacts.corpus_bytes)
        assert [(d["rule_id"], d["defined_term"]) for d in relations["definitions"]] == [("D2", "雲")]
        assert relations["references"] == relations["diagnostics"] == []
        snapshot = _snapshot(bundle)
        assert len(snapshot) == 17
        assert {e["path"]: e["sha256"] for e in outer["files"]} == {
            path: digest for path, digest in snapshot.items() if path != "manifest.json"
        }
        snapshots.append(snapshot)
    assert snapshots[0] == snapshots[1]


def test_lists_style_and_src_do_not_extend_relation_extraction(tmp_path):
    decoy = "この法律において「影」とは、物をいう。"
    citation = "この法律第一条の規定による。"
    raw = XML.replace(" 風🌱", decoy).replace(">風</Sentence>", f">{citation}</Sentence>")
    raw = raw.replace(" 気🎈", decoy + citation).replace("../sky.svg", citation)
    source = tmp_path / "variant.xml"
    source.write_bytes(raw.encode())
    bundle = _export(tmp_path, _compile(tmp_path, source), source)
    assert validate_okf(bundle, verify_source=True)["source_reverified"]
    doc = _json(bundle / "derived/relations.json")
    assert [(d["rule_id"], d["defined_term"]) for d in doc["definitions"]] == [("D2", "雲")]
    assert doc["references"] == doc["diagnostics"] == []


@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"])
@pytest.mark.parametrize("field", ["text", "src"])
def test_unicode_separators_survive_jsonl_and_full_replay(tmp_path, separator, field):
    marker = " 風🌱" if field == "text" else "../sky.svg"
    xml = _change(XML, marker, "x" + separator + "y")
    source = tmp_path / "source.xml"
    source.write_bytes(xml.encode())
    corpus = _compile(tmp_path, source)
    artifacts = verify_canonical_artifacts(corpus / "corpus.jsonl")
    assert artifacts.corpus_bytes.count(b"\n") == 8
    assert artifacts.projection_bytes.count(b"\n") == 7
    assert separator.encode() in artifacts.corpus_bytes
    assert (separator.encode() in artifacts.projection_bytes) == (field == "text")
    assert canonical_jsonl(artifacts.nodes) == artifacts.corpus_bytes
    assert canonical_projection_jsonl(artifacts.projection) == artifacts.projection_bytes
    bundle = _export(tmp_path, corpus, source)
    assert (bundle / "references/source.xml").read_bytes() == source.read_bytes()
    assert validate_okf(bundle, verify_source=True)["source_reverified"]
    appendix = _owner(artifacts.nodes, FIGURES)
    front, _ = _frontmatter((bundle / "source" / (appendix.version_id + ".md")).read_bytes())
    assert front["x-jlegal-metadata"]["attributes"] == dict(appendix.attributes)


@pytest.mark.parametrize("name", ["corpus.jsonl", "projection.jsonl"])
@pytest.mark.parametrize("tail", [b"", b"\n\n", b"\r\n"])
def test_lf_record_boundaries_remain_canonical(tmp_path, name, tail):
    corpus = _compile(tmp_path)
    path = corpus / name
    raw = path.read_bytes()
    assert raw.endswith(b"\n")
    path.write_bytes(raw[:-1] + tail)
    with pytest.raises(JLegalError, match="ARTIFACT_NOT_CANONICAL|BLANK_LINE|FINAL_LF"):
        verify_canonical_artifacts(corpus / "corpus.jsonl")


def test_caption_extra_item_and_remarks_count_towards_paths(tmp_path):
    caption = "<ParagraphCaption>表</ParagraphCaption>"
    xml = _change(XML, "          <ParagraphNum/>", caption + "<ParagraphNum/>")
    second = '<Item Num="2"><ItemSentence><Sentence>雨</Sentence></ItemSentence></Item>'
    xml = _change(xml, "</Item>", "</Item>" + second)
    remarks = "<Remarks><RemarksLabel>注</RemarksLabel><Sentence>白</Sentence></Remarks>"
    xml = _change(xml, "</StyleStructTitle>", "</StyleStructTitle>" + 2 * remarks)
    xml = _change(xml, "</Style>", "</Style>" + remarks)
    xml = _change(xml, "</AppdxStyle>", remarks + "</AppdxStyle>")
    nodes = _adapt(tmp_path, xml)
    lists = json.loads(dict(_owner(nodes, LISTS).attributes)[LISTS])
    assert lists[0] == [[6], "Sentence", [[[8, 11], [11, 12]]]]
    assert lists[-1] == [[7], "Sentence", [[[24, 26]]]]
    figures = json.loads(dict(_owner(nodes, FIGURES).attributes)[FIGURES])
    assert figures[0] == [[3, 4, 1], 3, "../sky.svg"]


def test_mixed_content_and_opaque_src_are_untrimmed(tmp_path):
    inline = ('<Line Style="dotted">\t<Ruby>雲<Rt>くも</Rt> <Rt>くも</Rt>　</Ruby>'
              '<Sub>下</Sub>\u00a0<Sup>上</Sup></Line> &#13;')
    xml = _change(XML, " 風🌱", inline)
    xml = _change(xml, " 気🎈", " &#13;\u00a0")
    xml = _change(xml, "../sky.svg", " ../空?x=1&amp;y=&quot;a&quot;&#13; ")
    nodes = _adapt(tmp_path, xml)
    paragraph = _owner(nodes, LISTS)
    start, end = json.loads(dict(paragraph.attributes)[LISTS])[0][2][0][0]
    assert paragraph.text[start:end] == "\t雲くも くも　下\u00a0上 \r"
    appendix = _owner(nodes, FIGURES)
    assert " \r\u00a0　末 夜" in appendix.text
    assert json.loads(dict(appendix.attributes)[FIGURES])[0] == [[3, 2, 1], 3, ' ../空?x=1&y="a"\r ']


@pytest.mark.parametrize("align,line_break,indent,style", [
    ("left", "0", "Paragraph", "dotted"), ("right", "1", "Item", "solid"),
    ("center", "true", "Subitem1", "double"), ("justify", "false", "Subitem10", "none"),
])
def test_reviewed_attribute_spellings(tmp_path, align, line_break, indent, style):
    xml = XML.replace('Align="left" LineBreak="true"', f'Align="{align}" LineBreak="{line_break}"')
    xml = xml.replace('Indent="Paragraph" WritingMode="horizontal"', f'Indent="{indent}" WritingMode="vertical"')
    xml = xml.replace('Style="double"', f'Style="{style}"').replace('Column Num="1"', 'Column Num="+01"')
    assert _owner(_adapt(tmp_path, xml), LISTS).text == EXPECTED["nodes"][5]["text"]


@pytest.mark.parametrize("old,new", [
    ("<List>", "<List extra='1'>"), ("<List>", "<List>　"),
    ("<ListSentence>", "<ListSentence unknown='1'>"),
    ("</ListSentence>", "</ListSentence>\u00a0"),
    ("<Sublist1>", "<Sublist1 Num='1'>"),
    ("<Sublist1Sentence>", "<Sublist1Sentence extra='1'>"),
    ("<Sublist2>", "<Sublist2>text"), ("<Sublist3>", "<Sublist3>　"),
    ("</Sublist3>", "<Sublist4/></Sublist3>"),
    ("<List>", "<List/><List>"), ("<ListSentence>", "<ListSentence/><ListSentence>"),
    ("<ListSentence>", "<ListSentence><Column><Sentence/></Column>"),
    ("<Sublist1Sentence>", "<Sublist1Sentence><Sentence/>"),
    ("<Sublist1>", "<Sublist2/><Sublist1>"), ("<Sublist2>", "<Sublist3/><Sublist2>"),
    ("</Sublist2>", "<Sublist2Sentence/></Sublist2>"),
    ("<Column>", "<Column/><Column>"), ("<Column>", "<Column><Item/>"),
    ("<Column>", '<Column Num="0">'), ("<Column>", '<Column Align="top">'),
    ("<Column>", '<Column LineBreak="yes">'), ("<Column>", '<Column Bogus="1">'),
    ("<Sentence/>", '<Sentence Num="-1"/>'), ("<Sentence/>", '<Sentence Num="+00"/>'),
    ("<Sentence/>", '<Sentence Num="１"/>'), ("<Sentence/>", '<Sentence Num=" 1"/>'),
    ("<Sentence/>", '<Sentence Function="other"/>'), ("<Sentence/>", '<Sentence Indent="Subitem11"/>'),
    ("<Sentence/>", '<Sentence WritingMode="diagonal"/>'), ("<Sentence/>", '<Sentence Foo="bar"/>'),
    ("<Sentence/>", "<Sentence><QuoteStruct/></Sentence>"),
    ("<Sentence/>", "<Sentence><ArithFormula/></Sentence>"),
    ("<Sentence/>", "<Sentence><NewProvision/></Sentence>"),
    ("<Sentence/>", "<Sentence><Article/></Sentence>"),
    ("<Sentence/>", "<Sentence><Unknown/></Sentence>"),
    ("<Sentence/>", "<Sentence><Rt/></Sentence>"),
    ("<Sentence/>", "<Sentence><Line><Line/></Line></Sentence>"),
    ("<Sentence/>", "<Sentence><Line Style='dash'/></Sentence>"),
    ("<Ruby>", '<Ruby lang="ja">'), ("<Ruby>", "<Ruby><Sub/>"),
    ("<Rt>", "<Rt><Sup/>"), ("<Rt>", '<Rt Num="2">'),
    ("<Sup>", "<Sup><Sub/>"), ("<Sub>", '<Sub style="a">'),
    ("</Item>", "<List/></Item>"), ("</Item>", "</Item><FigStruct/>"),
    ("</List>", "</List><Item/>"), ("</List>", "</List><ParagraphNum/>"),
    ("</LawBody>", "<ListSentence/></LawBody>"), ("</LawBody>", "<Sublist1/></LawBody>"),
    ("</LawBody>", "<Sublist4Sentence/></LawBody>"), ("</LawBody>", "<SentenceList/></LawBody>"),
    ("</LawBody>", "<NewProvision/></LawBody>"),
    ("</LawBody>", "<Novel><Sentence/></Novel></LawBody>"),
    ("<SupplProvision>", '<SupplProvision xmlns="urn:other">'),
    ("<Article ", '<Article xmlns:x="urn:other" x:Num="7" '),
    ("<List>", '<List xmlns="urn:other">'),
    ("<Sentence/>", '<x:Sentence xmlns:x="urn:other"/>'),
    ("<Column>", '<Column xmlns:x="urn:other" x:Num="1">'),
    ("<Style>", '<Style extra="1">'), ("<Style>", "<Style><Ruby/>"),
    ("<Style>", "<Style><FigStruct><Fig src='a'/></FigStruct>"),
    ("<Style>", "<Style><NewProvision/>"), ("<Style>", "<Style><Paragraph/>"),
    ("<Style>", "<Style><Fig/>"), ("<Style>", "<Style><Fig src=''/>"),
    ("<Style>", "<Style><Fig src=' \u00a0　'/>"),
    ("<Style>", "<Style><Fig src='x' alt='y'/>"),
    ("<Style>", "<Style><Fig src='x'> </Fig>"),
    ("<Style>", "<Style><Fig src='x'><Fig src='y'/></Fig>"),
    ("<Style>", '<Style xmlns="urn:other">'),
    ("<Style>", '<Style><x:Fig xmlns:x="urn:other" src="x"/>'),
    ("<Style>", '<Style><Fig xmlns:x="urn:other" x:src="x"/>'),
    ("<AppdxStyle ", '<AppdxStyle xmlns:x="urn:other" x:Num="7" '),
    ("<StyleStruct>", "<StyleStruct><Style/>"),
    ("<StyleStruct>", "<StyleStruct><Remarks/>"),
    ("<StyleStructTitle>", "<StyleStructTitle><Ruby/>"),
    ("<StyleStructTitle>", "<StyleStructTitle><Line/>"),
    ("</StyleStruct>", "<StyleStructTitle/></StyleStruct>"),
    ("</AppdxStyle>", "<RelatedArticleNum/></AppdxStyle>"),
    ("</AppdxStyle>", "<Unknown/></AppdxStyle>"),
    ("</MainProvision>", "<StyleStruct><Style><Fig src='x'/></Style></StyleStruct></MainProvision>"),
])
def test_unreviewed_structure_fails_for_bare_laws_and_envelopes(old, new):
    variant = _change(XML, old, new)
    for xml in (variant, _envelope(variant)):
        with pytest.raises(AdapterError, match=r"^EGOV_XML_UNSUPPORTED_STRUCTURE:[A-Za-z0-9]+$"):
            admit_egov_xml_bytes(xml.encode(), law_id=LAW_ID)


@pytest.mark.parametrize("start,end,replacement", [
    ("<Item ", "</Item>", ""),
    ("<ListSentence>", "</ListSentence>", "<SentenceList><Sentence/></SentenceList>"),
    ("<Sublist1Sentence>", "</Sublist1Sentence>", ""),
    ("<Sublist2Sentence>", "</Sublist2Sentence>", "<Sublist2Sentence/>"),
    ("<Sublist3Sentence>", "</Sublist3Sentence>", "<Sentence/>"),
    ("<SupplProvision>", "</SupplProvision>", "<MainProvision><Article><Paragraph><List/></Paragraph></Article></MainProvision>"),
    ("<AppdxStyle ", "</AppdxStyle>", "<AppdxStyle><Fig src='x'/></AppdxStyle>"),
    ("<AppdxStyle ", "</AppdxStyle>", "<AppdxStyle><StyleStruct><Fig src='x'/></StyleStruct></AppdxStyle>"),
])
def test_missing_or_misplaced_elements_cannot_fall_back_to_leaves(start, end, replacement):
    before, _, rest = XML.partition(start)
    _, _, after = rest.partition(end)
    assert before and after
    with pytest.raises(AdapterError, match="^EGOV_XML_UNSUPPORTED_STRUCTURE:"):
        admit_egov_xml_bytes((before + replacement + after).encode(), law_id=LAW_ID)


def test_unrelated_legacy_elements_remain_available(tmp_path):
    xml = XML[:XML.index("<SupplProvision>")] + """
    <AppdxStyle Num="3"><StyleStruct><Style>　 旧様式 </Style></StyleStruct></AppdxStyle>
    <AppdxFig Num="1"><FigStruct><Fig src="legacy.svg"/></FigStruct></AppdxFig>
    <AppdxTable Num="4"><Item Num="1"><ItemSentence><Column><Sentence>列</Sentence></Column>
    </ItemSentence></Item></AppdxTable></LawBody></Law>"""
    nodes = _adapt(tmp_path, xml)
    assert all(not {FIGURES, LISTS}.intersection(dict(n.attributes)) for n in nodes)
    assert any(node.text == "　 旧様式 " for node in nodes)
    assert any(node.text == "列" for node in nodes)


@pytest.mark.parametrize("old,new,tag", [
    ("<List>", "<List/><List>", "List"), ("<Style>", "<Style><Fig/>", "Fig"),
    ("</LawBody>", "<NewProvision/></LawBody>", "NewProvision"),
])
def test_bad_admission_and_cli_leave_no_partial_output(tmp_path, capsys, old, new, tag):
    source = tmp_path / "invalid.xml"
    source.write_bytes(_change(XML, old, new).encode())
    error = "EGOV_XML_UNSUPPORTED_STRUCTURE:" + tag
    with pytest.raises(AdapterError, match="^" + error + "$"):
        egov_xml_adapter(source, {"law_id": LAW_ID})
    args = [str(source), "--law-id", LAW_ID]
    assert cli.main(["validate-source", *args]) == 2
    assert error in capsys.readouterr().err
    destination = tmp_path / "output"
    command = ["compile", *args, "--adapter", "egov_xml", "--out-dir", str(destination)]
    assert cli.main(command) == 2
    assert error in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [source]
    destination.mkdir()
    (destination / "keep").write_bytes(b"untouched")
    before = _snapshot(tmp_path)
    assert cli.main(command) == 2
    assert _snapshot(tmp_path) == before
    assert not list(tmp_path.glob("output.stage.*"))


@pytest.mark.parametrize("key,old,new", [
    (LISTS, ' 風🌱</Sentence>\n              <Sentence Num="2" Function="proviso">風',
     ' 風</Sentence>\n              <Sentence Num="2" Function="proviso">🌱風'),
    (FIGURES, "../sky.svg", "other.svg"),
])
def test_structure_affects_parent_version_then_source_provenance_affects_every_version(tmp_path, key, old, new):
    variant = _change(XML, old, new)
    original = egov_xml_adapter(SOURCE, {"law_id": LAW_ID}).nodes
    changed = _adapt(tmp_path, variant)
    assert [(n.node_id, n.text) for n in original] == [(n.node_id, n.text) for n in changed]
    assert [a for a, b in zip(original, changed) if a.version_id != b.version_id] == [_owner(original, key)]
    baseline = read_jsonl(_compile(tmp_path / "base") / "corpus.jsonl")
    updated = read_jsonl(_compile(tmp_path / "new", tmp_path / "variant.xml") / "corpus.jsonl")
    assert len(baseline) == len(updated) == 8
    for a, b in zip(baseline, updated):
        assert a.node_id == b.node_id and a.text == b.text and a.version_id != b.version_id
        assert dict(a.attributes)["build_provenance_sha256"] != dict(b.attributes)["build_provenance_sha256"]


def _replace_attribute(node, key, value):
    attributes = dict(node.attributes)
    if value is None:
        del attributes[key]
    else:
        attributes[key] = value
    return replace(node, attributes=tuple(attributes.items()))


def _write_products(corpus, nodes, manifest):
    """Rebuild all identity-bearing products before exercising a verifier."""
    raw = canonical_jsonl(nodes)
    projected = canonical_projection_jsonl(make_projection(nodes))
    (corpus / "corpus.jsonl").write_bytes(raw)
    (corpus / "projection.jsonl").write_bytes(projected)
    manifest.update(corpus_sha256=_sha(raw), projection_sha256=_sha(projected))
    options = {k: manifest[k] for k in (
        "adapter", "adapter_version", "canonicalization", "hierarchy_status", "inputs",
        "required_input_roles", "build_recipe", "acquisition", "conversion", "rights",
    ) if k in manifest}
    manifest["build_options_sha256"] = _sha(canonical_json(options))
    (corpus / "manifest.json").write_bytes(canonical_json(manifest) + b"\n")


@pytest.mark.parametrize("key,omit", [(LISTS, False), (FIGURES, False), (LISTS, True), (FIGURES, True)])
def test_resealed_valid_but_false_attributes_require_source_replay(tmp_path, capsys, key, omit):
    corpus = _compile(tmp_path)
    path, metadata = corpus / "corpus.jsonl", corpus / "manifest.json"
    nodes = read_jsonl(path)
    original = _owner(nodes, key)
    values = json.loads(dict(original.attributes)[key])
    if key == LISTS:
        # Move a code point across a sentence boundary. All spans still join.
        values[0][2][0] = [[6, 8], [8, 10]]
    else:
        values[0][2] = "different.svg"
    altered = _replace_attribute(original, key, None if omit else _compact(values))
    assert altered.node_id == original.node_id and altered.version_id != original.version_id
    nodes[nodes.index(original)] = altered
    _write_products(corpus, nodes, _json(metadata))
    assert verify_manifest(path, metadata)["corpus_sha256"] == _sha(path.read_bytes())
    # Export rebuilds concepts, filenames, the index, relations and all outer
    # hashes for this syntactically consistent but false set of attributes.
    bundle = _export(tmp_path, corpus)
    assert validate_okf(bundle)["valid"]
    assert _json(bundle / "derived/relations.json")["corpus_sha256"] == _sha(path.read_bytes())
    assert _profile(bundle, EXPECTED, CASE)[0] == ["NODE_ATTRIBUTES"]
    with pytest.raises(JLegalError, match="^MANIFEST_REBUILD_CORPUS$"):
        verify_manifest(path, metadata, verify_inputs=True, source=SOURCE)
    with pytest.raises(LegalOKFError, match="^JLEGAL_OKF_CANONICAL$") as caught:
        validate_okf(bundle, verify_source=True)
    assert str(caught.value.__cause__) == "MANIFEST_REBUILD_CORPUS"
    assert cli.main(["validate-okf", str(bundle), "--verify-source"]) == 2
    assert "JLEGAL_OKF_CANONICAL" in capsys.readouterr().err


@pytest.mark.parametrize("key", [LISTS, FIGURES])
def test_invalid_attribute_syntax_fails_with_recomputed_ids_and_hashes(tmp_path, monkeypatch, key):
    corpus = _compile(tmp_path)
    path, metadata = corpus / "corpus.jsonl", corpus / "manifest.json"
    owner = _owner(read_jsonl(path), key)
    rows = [json.loads(line) for line in path.read_bytes().split(b"\n") if line]
    row, = [r for r in rows if r["node_id"] == owner.node_id]
    row["attributes"][key] = "[]"
    row["version_id"] = version_identifier(
        owner.node_id, owner.temporal, owner.text, owner.heading, owner.label, tuple(row["attributes"].items()),
    )
    path.write_bytes(b"".join(canonical_json(r) + b"\n" for r in rows))
    projected = corpus / "projection.jsonl"
    docs = [json.loads(line) for line in projected.read_bytes().split(b"\n") if line]
    doc, = [d for d in docs if d["node_id"] == owner.node_id]
    doc["version_id"] = row["version_id"]
    doc["projection_id"] = "projection_" + _sha((doc["version_id"] + "|full-node-v1|" + doc["text"]).encode())[:32]
    projected.write_bytes(b"".join(canonical_json(d) + b"\n" for d in docs))
    manifest = _json(metadata)
    manifest.update(corpus_sha256=_sha(path.read_bytes()), projection_sha256=_sha(projected.read_bytes()))
    metadata.write_bytes(canonical_json(manifest) + b"\n")
    monkeypatch.setattr(pipeline, "_rebuild_from_manifest", lambda *_: pytest.fail("unexpected replay"))
    with pytest.raises(ValidationError, match="NODE_ATTRIBUTES:" + key):
        verify_manifest(path, metadata, verify_inputs=True, source=SOURCE)


def test_resealed_malformed_embedded_xml_gets_the_same_admission_check(tmp_path):
    bundle = _export(tmp_path, _compile(tmp_path))
    source = bundle / "references/source.xml"
    raw = _change(XML, "<Style>", "<Style><Fig/>").encode()
    source.write_bytes(raw)
    digest = _sha(raw)
    corpus = bundle / "canonical"
    manifest = _json(corpus / "manifest.json")
    manifest["acquisition"]["sha256"] = digest
    item, = [entry for entry in manifest["inputs"] if entry["role"] == "source"]
    item.update(sha256=digest, uri=content_addressed_uri(digest))
    fingerprint = _sha(canonical_json({k: manifest[k] for k in ("build_recipe", "inputs")}))
    nodes = []
    for n in read_jsonl(corpus / "corpus.jsonl"):
        n = replace(n, source=replace(n.source, uri=item["uri"], sha256=digest))
        nodes.append(_replace_attribute(n, "build_provenance_sha256", fingerprint))
    _write_products(corpus, nodes, manifest)
    verify_manifest(corpus / "corpus.jsonl", corpus / "manifest.json")
    outer = _json(bundle / "manifest.json")
    outer.update(canonical_corpus_sha256=manifest["corpus_sha256"],
                 canonical_manifest_sha256=_sha((corpus / "manifest.json").read_bytes()))
    for entry in outer["files"]:
        entry["sha256"] = _sha((bundle / entry["path"]).read_bytes())
    (bundle / "manifest.json").write_bytes(canonical_json(outer) + b"\n")
    with pytest.raises(LegalOKFError, match="^JLEGAL_OKF_SOURCE_ADMISSION$") as caught:
        validate_okf(bundle)
    assert str(caught.value.__cause__) == "EGOV_XML_UNSUPPORTED_STRUCTURE:Fig"
    with pytest.raises(LegalOKFError, match="^JLEGAL_OKF_SOURCE_ADMISSION$"):
        _export(tmp_path / "again", corpus, source)
    assert not list((tmp_path / "again").iterdir())


@pytest.mark.parametrize("field,code", [("schema", "MANIFEST_KEYS"), ("adapter_version", "MANIFEST_TYPES")])
@pytest.mark.parametrize("value", [[], {}])
def test_non_scalar_versions_fail_before_replay(tmp_path, monkeypatch, field, code, value):
    corpus = _compile(tmp_path)
    path, metadata = corpus / "corpus.jsonl", corpus / "manifest.json"
    manifest = _json(metadata)
    manifest[field] = value
    _write_products(corpus, read_jsonl(path), manifest)
    monkeypatch.setattr(pipeline, "_rebuild_from_manifest", lambda *_: pytest.fail("unexpected replay"))
    with pytest.raises(ValidationError, match="^" + code + "$"):
        verify_manifest(path, metadata, verify_inputs=True, source=SOURCE)


@pytest.mark.parametrize("manifest_adapter,row_adapter", [("egov_xml", "xml"), ("json", "egov_xml")])
def test_resealed_manifest_and_row_disagree_before_rebuild(tmp_path, monkeypatch, manifest_adapter, row_adapter):
    if manifest_adapter == "egov_xml":
        source = SOURCE
        corpus = _compile(tmp_path)
    else:
        source = tmp_path / "generic.json"
        source.write_bytes(canonical_json({"jurisdiction": "Example", "authority": "Act", "law_number_key": "1",
                                           "nodes": [{"kind": "law", "locator": "root", "text": "Invented"}]}))
        corpus = tmp_path / "corpus"
        compile_corpus(source, adapter="json", corpus_id="generic", out_dir=corpus)
    path, metadata = corpus / "corpus.jsonl", corpus / "manifest.json"
    nodes = read_jsonl(path)
    node = nodes[-1]
    # Change just one row, making its source and schema internally consistent.
    nodes[-1] = replace(node, source=replace(node.source, adapter=row_adapter))
    _write_products(corpus, nodes, _json(metadata))
    verify_canonical_artifacts(path)
    monkeypatch.setattr(pipeline, "_rebuild_from_manifest", lambda *_: pytest.fail("unexpected replay"))
    with pytest.raises(ValidationError, match="^MANIFEST_NODE_ADAPTER$"):
        verify_manifest(path, metadata, verify_inputs=True, source=source)


@pytest.mark.parametrize("adapter,schema", [("egov_xml", "jori-corpus/v3"), ("json", "jori-corpus/v4")])
def test_row_schema_is_bound_to_adapter(adapter, schema):
    row = egov_xml_adapter(SOURCE, {"law_id": LAW_ID}).nodes[0].to_dict()
    row["schema"], row["source"]["adapter"] = schema, adapter
    with pytest.raises(ValueError, match="^CORPUS_SCHEMA_UNSUPPORTED:"):
        LegalNode.from_dict(row)


def test_generic_rows_keep_arbitrary_attributes_and_custom_adapters(tmp_path):
    node = egov_xml_adapter(SOURCE, {"law_id": LAW_ID}).nodes[0]
    for adapter in ("json", "xml", "html", "third_party"):
        other = replace(node, source=replace(node.source, adapter=adapter),
                        attributes=((LISTS, "not json"), (FIGURES, "x" * (2**20 + 1))))
        assert other.to_dict()["schema"] == "jori-corpus/v3"
        path = tmp_path / "generic.jsonl"
        path.write_bytes(canonical_jsonl([other]))
        assert read_jsonl(path) == [other]


@pytest.fixture(scope="module")
def original_nodes():
    return egov_xml_adapter(SOURCE, {"law_id": LAW_ID}).nodes


@pytest.mark.parametrize("key", [LISTS, FIGURES])
@pytest.mark.parametrize("fault", ["kind", "egov_tag", "empty", "spaced", "object", "broken", "deep", "escaped"])
def test_reserved_attributes_bind_owners_and_require_compact_json(original_nodes, key, fault):
    node = _owner(original_nodes, key)
    raw = dict(node.attributes)[key]
    with pytest.raises(ValueError, match="^NODE_ATTRIBUTES:" + key + "$"):
        if fault == "kind":
            replace(node, kind=NodeKind.LAW)
        elif fault == "egov_tag":
            _replace_attribute(node, "egov_tag", "Other")
        else:
            malformed = {
                "empty": "[]", "spaced": " " + raw, "object": "{}", "broken": "[",
                "deep": "[" * 2000 + "]" * 2000,
                "escaped": raw.replace("Sentence", r"\u0053entence").replace("雪", r"\u96ea"),
            }
            _replace_attribute(node, key, malformed[fault])


@pytest.mark.parametrize("records", [
    [[]], [[[3], "Sentence", [[[0, 24]]]]], [[[4, 2], "Sentence", [[[0, 24]]]]],
    [[[True], "Sentence", [[[0, 24]]]]], [[[4], "Other", [[[0, 24]]]]],
    [[[4], "Sentence", []]], [[[4], "Column", [[]]]], [[[4], "Sentence", [[[0, 1]], [[1, 24]]]]],
    [[[4], "Sentence", [[[0, 23]]]]], [[[4], "Sentence", [[[0, 25]]]]],
    [[[4], "Sentence", [[[True, 24]]]]], [[[4], "Sentence", [[[1.0, 24]]]]],
    [[[4], "Sentence", [[[-1, 24]]]]], [[[4], "Sentence", [[[2, 1], [1, 24]]]]],
    [[[4], "Sentence", [[[0, 1], [2, 24]]]]], [[[4], "Column", [[[0, 2]], [[1, 24]]]]],
    [[[4], "Sentence", [[[0, 1]]]], [[5], "Column", [[[2, 24]]]]],
])
def test_bad_list_records(original_nodes, records):
    with pytest.raises(ValueError, match="^NODE_ATTRIBUTES:@lists-v1$"):
        _replace_attribute(_owner(original_nodes, LISTS), LISTS, _compact(records))


@pytest.mark.parametrize("paths", [
    [[4], [4]], [[4], [6]], [[4], [4, 1]], [[4], [4, 3]], [[4], [4, 2, 2]],
    [[4], [4, 2], [4, 2, 2], [4, 2, 2, 2], [4, 2, 2, 2, 2]],
    [[4], [5], [4, 2]], [[4], [4, 2], [4, 4]], [[4], [4, 2], [5, 2]],
])
def test_bad_list_preorder(original_nodes, paths):
    records = [[path, "Sentence", [[[24, 24]]]] for path in paths]
    with pytest.raises(ValueError, match="^NODE_ATTRIBUTES:@lists-v1$"):
        _replace_attribute(_owner(original_nodes, LISTS), LISTS, _compact(records))


@pytest.mark.parametrize("records", [
    [[]], [[[1, 1], 0, "x"]], [[[0, 1, 1], 0, "x"]], [[[True, 1, 1], 0, "x"]],
    [[[1, 1, 1], True, "x"]], [[[1, 1, 1], -1, "x"]], [[[1, 1, 1], 999, "x"]],
    [[[1, 1, 1], 0, None]], [[[1, 1, 1], 0, "　"]], [[[1, 1, 2], 0, "x"]],
    [[[1, 1, 1], 1, "x"], [[1, 1, 2], 0, "y"]],
    [[[1, 1, 1], 0, "x"], [[1, 1, 1], 0, "x"]],
    [[[1, 1, 1], 0, "x"], [[1, 1, 3], 0, "x"]],
    [[[1, 1, 1], 0, "x"], [[1, 2, 1], 0, "x"]],
    [[[2, 1, 1], 0, "x"], [[1, 1, 1], 0, "x"]],
    [[[1, 1, 1], 16, "x"], [[2, 1, 1], 16, "y"]],
])
def test_bad_figure_records(original_nodes, records):
    with pytest.raises(ValueError, match="^NODE_ATTRIBUTES:@figures-v1$"):
        _replace_attribute(_owner(original_nodes, FIGURES), FIGURES, _compact(records))


def _law(*, paragraphs=(), styles=()):
    """Keep the fixed main provision and vary only the bounded structures."""
    parts = [XML[:XML.index("<SupplProvision>")]]
    if paragraphs:
        parts.append('<SupplProvision><SupplProvisionLabel>附則</SupplProvisionLabel>'
                     '<Article Num="1"><ArticleTitle>第一条</ArticleTitle>')
        for i, content in enumerate(paragraphs, 1):
            parts.append(f'<Paragraph Num="{i}"><ParagraphNum/>'
                         '<ParagraphSentence><Sentence/></ParagraphSentence>'
                         '<Item Num="1"><ItemSentence><Sentence/></ItemSentence></Item>'
                         f'{content}</Paragraph>')
        parts.append("</Article></SupplProvision>")
    for i, content in enumerate(styles, 1):
        parts.append(f'<AppdxStyle Num="{i}"><StyleStruct><Style>{content}</Style></StyleStruct></AppdxStyle>')
    return "".join(parts) + "</LawBody></Law>"


def _counted(field, n):
    if field == "FIGURES":
        return '<Fig src="図"/>' * n
    if field == "LIST_GROUPS":
        return "<List><ListSentence><Sentence/></ListSentence></List>" * n
    unit = "<Column><Sentence/></Column>" if field == "LIST_COLUMNS" else "<Sentence/>"
    return "<List><ListSentence>" + unit * n + "</ListSentence></List>"


@pytest.mark.parametrize("field,limit", [
    ("LIST_GROUPS", 10_000), ("LIST_COLUMNS", 10_000), ("LIST_SENTENCES", 50_000), ("FIGURES", 10_000),
])
def test_per_law_counts_accept_exact_limit_and_refuse_one_more_across_owners(tmp_path, field, limit):
    code = "EGOV_XML_LIMIT_" + field
    section, key = ("styles", FIGURES) if field == "FIGURES" else ("paragraphs", LISTS)
    full, one = _counted(field, limit), _counted(field, 1)
    node = _owner(_adapt(tmp_path, _law(**{section: [full]})), key)
    values = json.loads(dict(node.attributes)[key])
    if field == "LIST_COLUMNS":
        assert len(values[0][2]) == limit
    elif field == "LIST_SENTENCES":
        assert len(values[0][2][0]) == limit
    else:
        assert len(values) == limit
    with pytest.raises(AdapterError, match="^" + code + "$"):
        admit_egov_xml_bytes(_law(**{section: [full, one]}).encode(), law_id=LAW_ID)
    extra = _owner(_adapt(tmp_path, _law(**{section: [one]})), key)
    extra = replace(extra, locator=node.locator + "/extra")
    path = tmp_path / "rows.jsonl"
    path.write_bytes(canonical_jsonl([node, replace(extra, source_law_key="OtherLaw")]))
    assert len(read_jsonl(path)) == 2
    path.write_bytes(canonical_jsonl([node, extra]))
    with pytest.raises(ValidationError, match=code):
        read_jsonl(path)


def test_src_limit_counts_utf8_bytes_in_both_readers(tmp_path):
    src = "氷" * 1365 + "1"
    assert len(src.encode()) == 4096
    node = _owner(_adapt(tmp_path, _law(styles=[f'<Fig src="{src}"/>'])), FIGURES)
    assert dict(node.attributes)[FIGURES] == _compact([[[1, 1, 1], 0, src]])
    code = "^EGOV_XML_LIMIT_FIGURE_SRC_BYTES$"
    with pytest.raises(AdapterError, match=code):
        admit_egov_xml_bytes(_law(styles=[f'<Fig src="{src}2"/>']).encode(), law_id=LAW_ID)
    with pytest.raises(ValueError, match=code):
        _replace_attribute(node, FIGURES, _compact([[[1, 1, 1], 0, src + "2"]]))


def _sized_figures(size):
    """Fill an exact compact JSON byte budget independently of the writer."""
    records = [[[1, 1, i], 0, "海"] for i in range(1, 257)]
    width, remainder = divmod(size - len(_compact(records).encode()), len(records))
    for i, record in enumerate(records):
        record[2] += "x" * (width + (i < remainder))
        assert len(record[2].encode()) <= 4096
    encoded = _compact(records)
    assert len(encoded.encode()) == size
    return "".join(f'<Fig src="{src}"/>' for _, _, src in records), encoded


def _forbid_inner_decode(monkeypatch, forbidden):
    decode = json.loads

    def guarded(value, *args, **kwargs):
        if value == forbidden:
            pytest.fail("over-budget attribute reached inner JSON decoding")
        return decode(value, *args, **kwargs)

    monkeypatch.setattr(egov_structure.json, "loads", guarded)


def test_single_attribute_limit_is_checked_before_inner_json(tmp_path, monkeypatch):
    exact, expected = _sized_figures(1 << 20)
    over, forbidden = _sized_figures((1 << 20) + 1)
    node = _owner(_adapt(tmp_path, _law(styles=[exact])), FIGURES)
    assert dict(node.attributes)[FIGURES] == expected
    path = tmp_path / "one.jsonl"
    path.write_bytes(canonical_jsonl([node]))
    assert read_jsonl(path) == [node]
    code = "EGOV_XML_LIMIT_ATTRIBUTE_BYTES"
    with pytest.raises(AdapterError, match="^" + code + "$"):
        admit_egov_xml_bytes(_law(styles=[over]).encode(), law_id=LAW_ID)
    row = node.to_dict()
    row["attributes"][FIGURES] = forbidden
    path.write_bytes(canonical_json(row) + b"\n")
    _forbid_inner_decode(monkeypatch, forbidden)
    with pytest.raises(ValidationError, match=code):
        read_jsonl(path)


def test_combined_budget_includes_both_keys_and_rejects_one_extra_byte_before_decode(tmp_path, monkeypatch):
    group = _counted("LIST_GROUPS", 1)
    first = '[[[4],"Sentence",[[[0,0]]]]]'
    width = 900_000
    style, encoded = _sized_figures(width)
    last_size = (4 << 20) - len(first.encode()) - 4 * width
    final, expected = _sized_figures(last_size)
    over, forbidden = _sized_figures(last_size + 1)
    xml = _law(paragraphs=[group], styles=[style] * 4 + [final])
    nodes = _adapt(tmp_path, xml)
    owners = [n for n in nodes if {LISTS, FIGURES}.intersection(dict(n.attributes))]
    assert [dict(n.attributes).get(LISTS) or dict(n.attributes)[FIGURES] for n in owners] == [
        first, encoded, encoded, encoded, encoded, expected,
    ]
    path = tmp_path / "many.jsonl"
    # Exercise reader accounting in this explicit order, with the final
    # over-budget value distinct from all preceding values.
    records = [n.to_dict() for n in owners]
    path.write_bytes(b"".join(canonical_json(row) + b"\n" for row in records))
    assert read_jsonl(path) == owners
    code = "EGOV_XML_LIMIT_TOTAL_ATTRIBUTE_BYTES"
    with pytest.raises(AdapterError, match="^" + code + "$"):
        admit_egov_xml_bytes(_law(paragraphs=[group], styles=[style] * 4 + [over]).encode(), law_id=LAW_ID)
    records[-1]["attributes"][FIGURES] = forbidden
    path.write_bytes(b"".join(canonical_json(row) + b"\n" for row in records))
    _forbid_inner_decode(monkeypatch, forbidden)
    with pytest.raises(ValidationError, match=code):
        read_jsonl(path)
