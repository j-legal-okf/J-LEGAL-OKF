"""Same-paragraph each-item references in invented source XML."""

from __future__ import annotations

from pathlib import Path

import pytest

from jlegal_okf.legal_okf import export_okf, validate_okf
from jlegal_okf.relations import Citation, extract
from jlegal_okf.relations_index import build_relations, parse_relations, relations_bytes

from test_relations_extract import MP, art, item, law, para, ref, refs, tg
from test_relations_index import _assert_bundle_conformance, _binding, _compile


PHRASES = ("次の各号", "当該各号")
OWNER = (1, 1, 1, 1)
SENTENCE = OWNER + (1, 0)
FIRST_ARTICLE = (1, 1, 0)
ITEM_TARGETS = tg(OWNER + (2,), OWNER + (3,))


def each_item_law(sentence):
    return law(
        art("1", para("1", "総則。"))
        + art("2", para("1", sentence, items=item("1", "甲。") + item("2_2", "乙。")))
    )


def each_ref(surface, start=0, *, targets=ITEM_TARGETS):
    return ref("R2", OWNER, surface, SENTENCE, start, "resolved", targets=targets)


def unsupported(surface, start=0):
    return ref("U2", OWNER, surface, SENTENCE, start, "unresolved", reason="UNSUPPORTED_FORM")


@pytest.mark.parametrize("phrase", PHRASES)
@pytest.mark.parametrize("chapter", [False, True])
def test_items_of_sentence_paragraph_in_document_order(phrase, chapter):
    main = art(
        "1", para("1", "総則。", items=item("1", "別項の号。")),
        para("2", phrase + "に定める。", items=item("1", "甲。") + item("2_2", "乙。") + item("2", "丙。")),
    )
    if chapter:
        main = '<Chapter Num="1"><ChapterTitle>第一章</ChapterTitle>' + main + "</Chapter>"
    owner = MP + ((0, 1, 2) if chapter else (0, 2))
    assert extract(law(main)) == refs(
        ref("R2", owner, phrase, owner + (1, 0), 0, "resolved",
            targets=tg(owner + (2,), owner + (3,), owner + (4,))),
    )


@pytest.mark.parametrize("phrase", PHRASES)
def test_repeated_phrase_has_separate_evidence(phrase):
    sentence = phrase + "に定め、" + phrase + "に掲げる。"
    assert extract(each_item_law(sentence)) == refs(each_ref(phrase), each_ref(phrase, 8))


@pytest.mark.parametrize("phrase", PHRASES)
@pytest.mark.parametrize("prefix,start", [("に応じ", 3), ("それぞれ", 4)])
def test_non_particle_prefix_is_allowed(phrase, prefix, start):
    assert extract(each_item_law(prefix + phrase + "に定める。")) == refs(each_ref(phrase, start))


@pytest.mark.parametrize("phrase", PHRASES)
def test_no_items_has_no_target(phrase):
    root = law(art("1", para("1", "総則。")) + art("2", para("1", phrase + "に定める。")))
    assert extract(root) == refs(
        ref("R2", OWNER, phrase, SENTENCE, 0, "unresolved", reason="NO_TARGET"),
    )


@pytest.mark.parametrize("phrase", PHRASES)
@pytest.mark.parametrize("flag", ["Delete", "Hide"])
def test_inactive_item_prevents_partial_resolution(phrase, flag):
    root = law(
        art("1", para("1", "総則。"))
        + art("2", para("1", phrase + "に定める。",
                        items=item("1", "甲。") + item("2_2", "乙。", attrs=f' {flag}="true"')))
    )
    assert extract(root) == refs(
        ref("R2", OWNER, phrase, SENTENCE, 0, "unresolved", reason="INACTIVE_TARGET"),
    )


@pytest.mark.parametrize("phrase", PHRASES)
def test_item_sentence_keeps_existing_records(phrase):
    root = law(
        art("1", para("1", "総則。"))
        + art("2", para("1", "事項。", items=item("1", phrase + "に定める。") + item("2_2", "乙。")))
    )
    owner = OWNER + (2,)
    assert extract(root) == refs(
        ref("U2", owner, phrase + "に定める", owner + (1, 0), 0, "unresolved", reason="UNSUPPORTED_FORM"),
    )


@pytest.mark.parametrize("phrase", PHRASES)
@pytest.mark.parametrize("brackets", [("（", "）"), ("「", "」"), ("【「", "」】")])
def test_bracketed_phrase_is_masked(phrase, brackets):
    assert extract(each_item_law(brackets[0] + phrase + brackets[1] + "に定める。")) == refs()


def test_handled_and_unhandled_occurrences_share_sentence():
    assert extract(each_item_law("次の各号に定める事項及び当該各号に掲げる事項。")) == refs(
        each_ref("次の各号"), unsupported("に定める事項及び当該各号に掲げる事項", 4),
    )


# Full records captured from the unchanged extractor, then written by hand.
# In particular, only 又は / 若しくは / 並びに allow the old 前条 scan to start.
@pytest.mark.parametrize("phrase", PHRASES)
@pytest.mark.parametrize("connector,previous_start", [("及び", None), ("又は", 6), ("若しくは", 8), ("並びに", 7)])
def test_following_connector_keeps_existing_records(phrase, connector, previous_start):
    expected = (
        refs(unsupported(phrase + connector + "前条")) if previous_start is None
        else refs(unsupported(phrase + connector), each_ref("前条", previous_start, targets=tg(FIRST_ARTICLE)))
    )
    assert extract(each_item_law(phrase + connector + "前条。")) == expected


@pytest.mark.parametrize("phrase", PHRASES)
@pytest.mark.parametrize("connector", ["及び", "又は", "若しくは", "並びに"])
@pytest.mark.parametrize("whitespace", ["", " \t\n　"])
def test_preceding_connector_keeps_existing_records(phrase, connector, whitespace):
    surface = "第三条" + connector + whitespace + phrase + "に定める"
    assert extract(each_item_law(surface + "。")) == refs(unsupported(surface))


@pytest.mark.parametrize("sentence,expected", [
    ("甲当該各号法第一条。", refs(
        ref("X1", OWNER, "第一条", SENTENCE, 6, "external", citation=Citation("甲当該各号法", 0, 6, 1, ())),
    )),
    ("甲当該各号に関する法第一条。", refs(
        ref("X1", OWNER, "第一条", SENTENCE, 10, "external", citation=Citation("甲当該各号に関する法", 0, 10, 1, ())),
    )),
    ("甲次の各号法第一条。", refs(unsupported("甲次の各号法第一条"))),
    ("甲次の各号に関する法第一条。", refs(unsupported("甲次の各号に関する法第一条"))),
], ids=["terminal-law-title", "concerning-law-title", "terminal-next-items", "concerning-next-items"])
def test_law_titles_keep_existing_records(sentence, expected):
    assert extract(each_item_law(sentence)) == expected


def test_comma_does_not_chain_with_previous_article():
    assert extract(each_item_law("次の各号、前条")) == refs(
        each_ref("次の各号"), each_ref("前条", 5, targets=tg(FIRST_ARTICLE)),
    )
    assert extract(each_item_law("前条、次の各号に定める。")) == refs(
        each_ref("前条", 0, targets=tg(FIRST_ARTICLE)), each_ref("次の各号", 3),
    )


def test_general_reference_in_remaining_piece():
    assert extract(each_item_law("この法律第一条の規定により次の各号に定める。")) == refs(
        ref("R1", OWNER, "この法律第一条", SENTENCE, 0, "resolved", targets=tg(FIRST_ARTICLE)),
        each_ref("次の各号", 13),
    )


EACH_ITEM_XML = """<Law LawType="Act"><LawNum>令和元年法律第一号</LawNum><LawBody>
<LawTitle>甲法</LawTitle><MainProvision><Chapter Num="1"><ChapterTitle>第一章</ChapterTitle>
<Article Num="1"><ArticleTitle>第一条</ArticleTitle>
<Paragraph Num="1"><ParagraphNum>１</ParagraphNum>
<ParagraphSentence><Sentence>通常の規定。</Sentence></ParagraphSentence>
<Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Sentence>別の事項。</Sentence></ItemSentence></Item>
</Paragraph>
<Paragraph Num="2"><ParagraphNum>２</ParagraphNum>
<ParagraphSentence><Sentence>次の各号に掲げる事項は、当該各号に定める。</Sentence></ParagraphSentence>
<Item Num="1"><ItemTitle>一</ItemTitle><ItemSentence><Sentence>最初の事項。</Sentence></ItemSentence></Item>
<Item Num="2_2"><ItemTitle>二の二</ItemTitle><ItemSentence><Sentence>枝番号の事項。</Sentence></ItemSentence></Item>
<Item Num="2"><ItemTitle>二</ItemTitle><ItemSentence><Sentence>最後の事項。</Sentence></ItemSentence></Item>
</Paragraph></Article></Chapter></MainProvision></LawBody></Law>"""

# Hand-written paths and locators preserve the source's nonnumeric item order.
EACH_ITEM_OWNER = (1, 1, 0, 1, 2)
EACH_ITEM_SENTENCE = (1, 1, 0, 1, 2, 1, 0)
EACH_ITEM_TARGETS = (
    (1, 1, 0, 1, 2, 2),
    (1, 1, 0, 1, 2, 3),
    (1, 1, 0, 1, 2, 4),
)
EACH_ITEM_PARAGRAPH = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1/article/article-1/paragraph/paragraph-2"
EACH_ITEM_LOCATORS = (
    EACH_ITEM_PARAGRAPH + "/item/item-1",
    EACH_ITEM_PARAGRAPH + "/item/item-2-2",
    EACH_ITEM_PARAGRAPH + "/item/item-2",
)


def test_each_item_references_bind_roundtrip_and_export(tmp_path):
    source, law, nodes, digests = _compile(tmp_path, EACH_ITEM_XML, stem="each-item")
    assert extract(law) == refs(
        ref("R2", EACH_ITEM_OWNER, "次の各号", EACH_ITEM_SENTENCE, 0,
            "resolved", targets=tg(*EACH_ITEM_TARGETS)),
        ref("R2", EACH_ITEM_OWNER, "当該各号", EACH_ITEM_SENTENCE, 12,
            "resolved", targets=tg(*EACH_ITEM_TARGETS)),
    )
    expected = {
        "schema": "jlegal-relations/v1",
        "ruleset": "1-dev",
        **digests,
        "definitions": [],
        "references": [
            {
                "rule_id": "R2",
                "source": _binding(nodes, EACH_ITEM_PARAGRAPH),
                "surface": "次の各号",
                "evidence": {"path": [1, 1, 0, 1, 2, 1, 0], "start": 0, "end": 4},
                "status": "resolved",
                "targets": [_binding(nodes, locator) for locator in EACH_ITEM_LOCATORS],
            },
            {
                "rule_id": "R2",
                "source": _binding(nodes, EACH_ITEM_PARAGRAPH),
                "surface": "当該各号",
                "evidence": {"path": [1, 1, 0, 1, 2, 1, 0], "start": 12, "end": 16},
                "status": "resolved",
                "targets": [_binding(nodes, locator) for locator in EACH_ITEM_LOCATORS],
            },
        ],
        "diagnostics": [],
    }
    document = build_relations(law, nodes, **digests)
    assert document == expected
    assert parse_relations(relations_bytes(document)) == expected

    artifacts = tmp_path / "each-item-corpus"
    bundle = Path(export_okf(
        artifacts / "corpus.jsonl", artifacts / "manifest.json", tmp_path / "each-item-bundle",
        source=source,
    )["bundle"])
    raw = (bundle / "derived/relations.json").read_bytes()
    assert raw == relations_bytes(expected)
    assert parse_relations(raw) == expected
    assert validate_okf(bundle)["relations"] == {
        "ruleset": "1-dev",
        "ruleset_provisional": True,
        "definitions": 0,
        "resolved": 2,
        "external": 0,
        "unresolved": 0,
    }
    _assert_bundle_conformance(tmp_path, source, nodes, digests, artifacts, bundle)
