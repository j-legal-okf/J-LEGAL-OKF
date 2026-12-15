"""Run the consumer example against bundles of invented laws."""

import argparse
from dataclasses import replace
import hashlib
from importlib.util import find_spec, module_from_spec, spec_from_file_location
from pathlib import Path
from xml.etree.ElementTree import fromstring

import pytest

import jlegal_okf
from jlegal_okf import cli, legal_okf
from jlegal_okf.egov import admit_egov_xml_bytes, egov_xml_adapter
from jlegal_okf.model import canonical_json
from jlegal_okf.pipeline import compile_corpus, read_jsonl
from jlegal_okf.relations import Citation, Evidence, MainArticle, extract, law_title, main_articles
from jlegal_okf.relations_index import RelationsError, bind_nodes, parse_relations, relations_bytes


EXAMPLE = Path(__file__).resolve().parents[1] / "examples/external_citations"
REFERRING = EXAMPLE / "referring_law.xml"
CITED = EXAMPLE / "cited_law.xml"
REFERRING_ID = "SyntheticExternalReferring"
CITED_ID = "SyntheticExternalCited"
STAMP = "2024-01-01T00:00:00Z"
CORPUS = "canonical/corpus.jsonl"
SOURCE = "references/source.xml"
RELATIONS = "derived/relations.json"
MAIN = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1"
A3 = MAIN + "/chapter/chapter-1/article/article-3"
A3_2 = MAIN + "/chapter/chapter-1/article/article-3-2"
A4 = MAIN + "/chapter/chapter-2/article/article-4"

# Rule, title, article and branch, surface, display, XML path, character span.
P3 = (1, 1, 0, 1, 1)
P4 = (1, 1, 1, 1, 1)
RECORDS = [
    ("X1", "乙法", 3, (), "第三条", "乙法第三条", (*P3, 0), 2, 5),
    ("X1", "乙法", 3, (), "第三条", "乙法第三条", (*P3, 1), 2, 5),
    ("X1", "乙法", 4, (), "第四条", "乙法第四条", (*P3, 1), 7, 10),
    ("X1", "乙法", 3, (2,), "第三条の二", "乙法第三条の二", (*P3, 2), 2, 7),
    ("X1", "乙法", 4, (), "第四条", "乙法第四条", (*P3, 3), 2, 5),
    ("X1", "乙法", 9, (), "第九条", "乙法第九条", (*P3, 3), 7, 10),
    ("X1", "丙法", 2, (), "第二条", "丙法第二条", (*P4, 0), 2, 5),
    ("X1", "乙法", 6, (), "第六条", "乙法第六条", (*P4, 1), 3, 6),
    ("X2", "乙法", 3, (), "第三条から第五条まで", "乙法第三条から第五条まで", (*P4, 2), 2, 12),
]
LINK_REASONS = ("LINKED", "LINKED", "LINKED", "LINKED", "LINKED", "NO_ARTICLE",
                "NO_BUNDLE", "INACTIVE_ARTICLE", "RANGE_NOT_EXPANDED")
NO_BUNDLE_REASONS = ("NO_BUNDLE",) * 8 + ("RANGE_NOT_EXPANDED",)
AMBIGUOUS_BUNDLE_REASONS = ("AMBIGUOUS_BUNDLE",) * 6 + (
    "NO_BUNDLE", "AMBIGUOUS_BUNDLE", "RANGE_NOT_EXPANDED",
)
LINK_LOCATORS = (A3, A3, A4, A3_2, A4, None, None, None, None)


def _bundle(root, source, official_id, *, mapped=True):
    mapping = {"law_id": official_id} if mapped else None
    acquisition = egov_xml_adapter(source, mapping=mapping).source_metadata
    assert acquisition["official_law_id"] == official_id
    compiled = compile_corpus(
        source, adapter="egov_xml", mapping=mapping, acquisition=acquisition,
        corpus_id=root.name, converted_at=STAMP, out_dir=root / "corpus",
    )
    bundle = root / "bundle"
    legal_okf.export_okf(compiled["corpus"], compiled["manifest"], bundle, source=source)
    return bundle


@pytest.fixture(scope="module")
def example():
    spec = spec_from_file_location("link_external", EXAMPLE / "link_external.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def bundles(tmp_path_factory):
    root = tmp_path_factory.mktemp("external-citations")
    return _bundle(root / "referring", REFERRING, REFERRING_ID), _bundle(root / "cited", CITED, CITED_ID)


def _expected(reasons, *, cited=None, locators=(None,) * len(RECORDS)):
    nodes = {node.locator: node for node in read_jsonl(cited / CORPUS)} if cited else {}
    expected = []
    for record, reason, locator in zip(RECORDS, reasons, locators, strict=True):
        rule, title, article, branch, surface, display, path, start, end = record
        target = None
        if locator is not None:
            node = nodes[locator]
            target = {
                "law_id": node.law_id, "node_id": node.node_id, "version_id": node.version_id,
                "locator": locator, "official_law_id": CITED_ID,
                "source_sha256": hashlib.sha256((cited / SOURCE).read_bytes()).hexdigest(),
            }
        expected.append({
            "rule_id": rule, "surface": surface,
            "evidence": {"path": list(path), "start": start, "end": end},
            "law_title": title, "article": article, "branch": list(branch),
            "status": "linked" if locator is not None else "text", "reason": reason,
            "display": display, "target": target,
        })
    return expected


def test_fixture_extraction():
    law = admit_egov_xml_bytes(REFERRING.read_bytes(), law_id=REFERRING_ID).law
    expected = [
        (rule, surface, Evidence(path, start, end), "external",
         Citation(title, 0, 2, article, branch, 5, ()) if rule == "X2"
         else Citation(title, 0, 2, article, branch))
        for rule, title, article, branch, surface, _display, path, start, end in RECORDS
    ]
    assert [(r.rule_id, r.surface, r.evidence, r.status, r.citation)
            for r in extract(law).references] == expected


def test_links_single_enumerated_and_branch_citations(example, bundles):
    referring, cited = bundles
    assert example.link_external_citations(referring, [cited]) == _expected(
        LINK_REASONS, cited=cited, locators=LINK_LOCATORS,
    )


def test_no_cited_bundle(example, bundles):
    referring, _ = bundles
    assert example.link_external_citations(referring, []) == _expected(NO_BUNDLE_REASONS)


def test_different_source_versions_are_ambiguous(example, bundles, tmp_path):
    referring, cited = bundles
    source = tmp_path / "changed.xml"
    source.write_text(CITED.read_text(encoding="utf-8").replace(
        "架空の台帳を保存する。", "架空の台帳を保管する。", 1,
    ), encoding="utf-8")
    revised = _bundle(tmp_path / "revised", source, CITED_ID)
    assert (revised / SOURCE).read_bytes() != (cited / SOURCE).read_bytes()
    assert example.link_external_citations(referring, [cited, revised]) == _expected(AMBIGUOUS_BUNDLE_REASONS)
    assert example.link_external_citations(referring, [revised, cited]) == _expected(AMBIGUOUS_BUNDLE_REASONS)


def test_same_title_in_two_laws_is_ambiguous(example, bundles, tmp_path):
    referring, cited = bundles
    other = _bundle(tmp_path / "other-law", CITED, "SyntheticExternalOther")
    assert example.link_external_citations(referring, [cited, other]) == _expected(AMBIGUOUS_BUNDLE_REASONS)


def test_duplicate_corpora_count_once(example, bundles, tmp_path):
    referring, cited = bundles
    duplicate = _bundle(tmp_path / "duplicate", CITED, CITED_ID)
    assert duplicate != cited
    assert (duplicate / CORPUS).read_bytes() == (cited / CORPUS).read_bytes()
    expected = _expected(LINK_REASONS, cited=cited, locators=LINK_LOCATORS)
    assert example.link_external_citations(referring, [cited, cited]) == expected
    assert example.link_external_citations(referring, [cited, duplicate]) == expected


def test_same_source_with_different_build_recipes_is_ambiguous(example, bundles, tmp_path):
    referring, _ = bundles
    source = tmp_path / "with-id.xml"
    source.write_text(CITED.read_text(encoding="utf-8").replace(
        '<Law LawType="Act">', f'<Law LawType="Act" LawId="{CITED_ID}">', 1,
    ), encoding="utf-8")
    mapped = _bundle(tmp_path / "mapped", source, CITED_ID)
    unmapped = _bundle(tmp_path / "unmapped", source, CITED_ID, mapped=False)
    assert hashlib.sha256((mapped / SOURCE).read_bytes()).digest() == hashlib.sha256(
        (unmapped / SOURCE).read_bytes(),
    ).digest()
    assert (mapped / CORPUS).read_bytes() != (unmapped / CORPUS).read_bytes()
    assert example.link_external_citations(referring, [mapped, unmapped]) == _expected(AMBIGUOUS_BUNDLE_REASONS)


def test_excludes_referring_law_by_official_id(example, bundles, tmp_path):
    referring, cited = bundles
    assert example.link_external_citations(referring, [referring, cited]) == _expected(
        LINK_REASONS, cited=cited, locators=LINK_LOCATORS,
    )
    same_id = _bundle(tmp_path / "same-id", CITED, REFERRING_ID)
    assert example.link_external_citations(referring, [same_id]) == _expected(NO_BUNDLE_REASONS)


@pytest.mark.parametrize("kind", ["referring", "candidate", "excluded-by-title"])
def test_validation_error_propagates_before_reading_bundles(example, bundles, tmp_path, monkeypatch, kind):
    referring, cited = bundles
    source, law_id = (CITED, CITED_ID) if kind == "candidate" else (REFERRING, REFERRING_ID)
    tampered = _bundle(tmp_path / kind, source, law_id)
    path = tampered / RELATIONS
    document = parse_relations(path.read_bytes())
    document["source_sha256"] = "0" * 64
    path.write_bytes(relations_bytes(document))
    manifest = legal_okf._bundle_manifest(
        tampered, hashlib.sha256((tampered / CORPUS).read_bytes()).hexdigest(),
        hashlib.sha256((tampered / "canonical/manifest.json").read_bytes()).hexdigest(),
    )
    (tampered / "manifest.json").write_bytes(canonical_json(manifest) + b"\n")

    def premature_read(*args, **kwargs):
        pytest.fail("example admitted source XML before every bundle passed validation")

    monkeypatch.setattr(example, "admit_egov_xml_bytes", premature_read)
    with pytest.raises(legal_okf.LegalOKFError, match="^JLEGAL_OKF_RELATIONS_TAMPERED$"):
        if kind == "referring":
            example.link_external_citations(tampered, [cited])
        else:
            example.link_external_citations(referring, [cited, tampered])


def test_deleted_duplicate_article_is_still_ambiguous(example, bundles, tmp_path):
    referring, _ = bundles
    source = tmp_path / "duplicate-article.xml"
    source.write_text(CITED.read_text(encoding="utf-8").replace(
        '<Article Num="6" Delete="true">\n          <ArticleTitle>第六条</ArticleTitle>',
        '<Article Num="3" Delete="true">\n          <ArticleTitle>第三条</ArticleTitle>', 1,
    ), encoding="utf-8")
    cited = _bundle(tmp_path / "duplicate-article", source, CITED_ID)
    reasons = ("AMBIGUOUS_ARTICLE", "AMBIGUOUS_ARTICLE", "LINKED", "LINKED", "LINKED",
               "NO_ARTICLE", "NO_BUNDLE", "NO_ARTICLE", "RANGE_NOT_EXPANDED")
    assert example.link_external_citations(referring, [cited]) == _expected(
        reasons, cited=cited, locators=(None, None, A4, A3_2, A4, None, None, None, None),
    )


def test_example_remains_outside_package_and_cli():
    assert not hasattr(jlegal_okf, "link_external_citations")
    assert find_spec("jlegal_okf.link_external") is None
    assert find_spec("jlegal_okf.external_citations") is None
    subcommands = next(action for action in cli.build_parser()._actions
                       if isinstance(action, argparse._SubParsersAction))
    assert set(subcommands.choices) == {
        "validate-source", "compile", "validate", "fetch", "export-okf", "validate-okf",
    }


def test_law_title_handles_absence_and_root_fallback():
    assert law_title(fromstring("<Law><LawBody/></Law>")) is None
    assert law_title(fromstring("<Law><LawTitle>　甲法 </LawTitle><LawBody/></Law>")) == "甲法"


def test_main_articles_preserves_order_and_inactive_ancestors():
    law = fromstring("""<Law><LawBody><MainProvision>
      <Chapter Delete="true"><Article Num="5_2"/></Chapter>
      <Article Num="3"/><Article/>
    </MainProvision><SupplProvision><Article Num="1"/></SupplProvision></LawBody></Law>""")
    assert main_articles(law) == [
        MainArticle((0, 0, 0, 0), (5, (2,)), True),
        MainArticle((0, 0, 1), (3, ()), False),
        MainArticle((0, 0, 2), None, False),
    ]


def test_bind_nodes_preserves_existing_error_codes(bundles):
    _, cited = bundles
    law = admit_egov_xml_bytes((cited / SOURCE).read_bytes(), law_id=CITED_ID).law
    nodes = read_jsonl(cited / CORPUS)
    chapter = next(node for node in nodes if node.kind.value == "chapter")
    wrong_parent = replace(chapter, parent_id=None)
    for value, code in [
        ([], "LAW"),
        ([*nodes, chapter], "DUPLICATE"),
        ([node for node in nodes if node != chapter], "UNMATCHED"),
        ([wrong_parent if node == chapter else node for node in nodes], "IDENTITY"),
    ]:
        with pytest.raises(RelationsError, match=f"^JLEGAL_RELATIONS_BINDING_{code}$"):
            bind_nodes(law, value)
