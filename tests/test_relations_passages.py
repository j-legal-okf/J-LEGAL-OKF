"""Relative paragraph passages, with hand-written records and invariants."""

from __future__ import annotations

from copy import deepcopy
from itertools import product
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from jlegal_okf.legal_okf import export_okf, validate_okf
from jlegal_okf.relations import Target, extract as _extract
from jlegal_okf.relations_index import build_relations, parse_relations, relations_bytes

from test_relations_extract import MP, art, item, law, para, ref, refs, tg
from test_relations_index import _assert_bundle_conformance, _binding, _compile


MODES = ("article", "article-paragraph", "paragraph")
QUALIFIERS = ("本文", "ただし書", "各号列記以外の部分")
FUNCTIONS = {"本文": "main", "ただし書": "proviso"}
MAIN = '<Sentence Function="main">原則。</Sentence>'
PROVISO = '<Sentence Function="proviso">例外。</Sentence>'


def passage_paragraph(num="1", body=MAIN + MAIN + PROVISO, *, items=None,
                      attrs="", box_attrs="", extra=""):
    if items is None:
        items = item("1", "事項。")
    return (f'<Paragraph Num="{num}"{attrs}><ParagraphNum>項</ParagraphNum>'
            f"<ParagraphSentence{box_attrs}>{body}</ParagraphSentence>{extra}{items}</Paragraph>")


def passage_frame(mode, direction, qualifier, *, join="", target=None, chapters=False):
    suffix = "第一項" if mode == "article-paragraph" else ""
    surface = direction + ("項" if mode == "paragraph" else "条") + suffix + join + qualifier
    target_num = "2" if mode == "paragraph" and direction == "次" else "1"
    target = passage_paragraph(target_num) if target is None else target
    if mode == "paragraph":
        source = para("2" if direction == "前" else "1", surface + "の規定による。")
        paragraphs = (target, source) if direction == "前" else (source, target)
        main = art("1", *paragraphs)
        owner = MP + ((0, 2) if direction == "前" else (0, 1))
        target_path = MP + ((0, 1) if direction == "前" else (0, 2))
    else:
        target_article = art("1" if direction == "前" else "2", target)
        source_article = art("2" if direction == "前" else "1", para("1", surface + "の規定による。"))
        main = target_article + source_article if direction == "前" else source_article + target_article
        owner = MP + ((1, 1) if direction == "前" else (0, 1))
        target_path = MP + ((0, 1) if direction == "前" else (1, 1))
    if chapters:
        main = '<Chapter Num="1"><ChapterTitle>第一章</ChapterTitle>' + main + "</Chapter>"
        owner = MP + (0, owner[len(MP)] + 1) + owner[len(MP) + 1:]
        target_path = MP + (0, target_path[len(MP)] + 1) + target_path[len(MP) + 1:]
    return law(main), owner, target_path, surface


def _children(element):
    return [child for child in element if isinstance(child.tag, str)]


def _at(root, path):
    for index in path:
        root = _children(root)[index]
    return root


def _name(element):
    return element.tag.rsplit("}", 1)[-1]


def assert_passage_shape(root, record):
    """Check public target paths without using the extractor's tree helpers."""
    assert record.status == "resolved"
    assert record.reason is record.citation is None
    assert len(record.targets) == 1
    (target,) = record.targets
    paragraph = _at(root, target.path)
    assert _name(paragraph) == "Paragraph"
    boxes = [(index, child) for index, child in enumerate(_children(paragraph))
             if _name(child) == "ParagraphSentence"]
    assert len(boxes) == 1
    box_index, box = boxes[0]
    assert _children(box)
    assert all(_name(child) == "Sentence" for child in _children(box))
    assert target.passages
    assert tuple(sorted(set(target.passages))) == target.passages
    for path in (target.path, *target.passages):
        for length in range(len(path) + 1):
            for key, value in _at(root, path[:length]).attrib.items():
                if key.rsplit("}", 1)[-1] in {"Delete", "Hide"}:
                    assert value.strip().lower() != "true"
    for path in target.passages:
        assert path[:-1] == target.path + (box_index,)
        assert _name(_at(root, path)) == "Sentence"
        assert _children(box)[path[-1]] is _at(root, path)


def extract(root):
    """Check every resolved record, including ordinary comparison references."""
    result = _extract(root)
    for record in result.references:
        if record.status != "resolved":
            continue
        assert record.reason is record.citation is None
        assert record.targets
        paths = tuple(target.path for target in record.targets)
        assert tuple(sorted(set(paths))) == paths
        for target in record.targets:
            node = _at(root, target.path)
            parent = _at(root, target.path[:-1])
            assert _name(node) in {"Article", "Paragraph", "Item"}
            assert _children(parent)[target.path[-1]] is node
            if _name(node) == "Paragraph":
                assert _name(parent) == "Article"
            elif _name(node) == "Item":
                assert _name(parent) == "Paragraph"
            else:
                assert _name(parent) in {"MainProvision", "Chapter"}
            for length in range(len(target.path) + 1):
                for key, value in _at(root, target.path[:length]).attrib.items():
                    if key.rsplit("}", 1)[-1] in {"Delete", "Hide"}:
                        assert value.strip().lower() != "true"
            if target.passages:
                assert_passage_shape(root, record)
    return result


def check_resolved(case, indices, *, box=1):
    root, owner, target, surface = case
    expected = ref("R2", owner, surface, owner + (1, 0), 0, "resolved",
                   targets=(Target(target, tuple(target + (box, index) for index in indices)),))
    assert extract(root) == refs(expected)
    assert_passage_shape(root, expected)


def check_failed(case, reason):
    root, owner, _, surface = case
    assert extract(root) == refs(ref("R2", owner, surface, owner + (1, 0), 0,
                                    "unresolved", reason=reason))


# Literal examples cover all three origins, both Functions, next, and optional の.
@pytest.mark.parametrize("mode,direction,join,qualifier,owner,target,indices", [
    ("article", "前", "", "本文", (1, 1, 1, 1), (1, 1, 0, 1), (0, 1)),
    ("article", "前", "の", "ただし書", (1, 1, 1, 1), (1, 1, 0, 1), (2,)),
    ("article-paragraph", "前", "", "本文", (1, 1, 1, 1), (1, 1, 0, 1), (0, 1)),
    ("article-paragraph", "前", "の", "ただし書", (1, 1, 1, 1), (1, 1, 0, 1), (2,)),
    ("paragraph", "前", "", "本文", (1, 1, 0, 2), (1, 1, 0, 1), (0, 1)),
    ("paragraph", "前", "の", "ただし書", (1, 1, 0, 2), (1, 1, 0, 1), (2,)),
    ("article", "次", "の", "本文", (1, 1, 0, 1), (1, 1, 1, 1), (0, 1)),
    ("article", "次", "", "ただし書", (1, 1, 0, 1), (1, 1, 1, 1), (2,)),
    ("article-paragraph", "次", "の", "本文", (1, 1, 0, 1), (1, 1, 1, 1), (0, 1)),
    ("article-paragraph", "次", "", "ただし書", (1, 1, 0, 1), (1, 1, 1, 1), (2,)),
    ("paragraph", "次", "の", "本文", (1, 1, 0, 1), (1, 1, 0, 2), (0, 1)),
    ("paragraph", "次", "", "ただし書", (1, 1, 0, 1), (1, 1, 0, 2), (2,)),
])
def test_main_and_proviso_full_records(mode, direction, join, qualifier, owner, target, indices):
    case = passage_frame(mode, direction, qualifier, join=join)
    assert case[1:3] == (owner, target)
    check_resolved(case, indices)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("direction,join", [("前", ""), ("次", "の")])
def test_item_preamble_selects_all_direct_sentences_without_function(mode, direction, join):
    num = "2" if mode == "paragraph" and direction == "次" else "1"
    target = passage_paragraph(num, '<Sentence>第一文。</Sentence><Sentence>第二文。</Sentence>')
    check_resolved(passage_frame(mode, direction, "各号列記以外の部分", join=join, target=target), (0, 1))


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("qualifier", ("本文", "ただし書"))
@pytest.mark.parametrize("body", [
    '<Sentence>原則。</Sentence><Sentence>例外。</Sentence>',
    MAIN + '<Sentence>例外。</Sentence>',
    MAIN + '<Sentence Function="unknown">例外。</Sentence>',
    MAIN + '<Sentence Function=" main ">例外。</Sentence>',
    MAIN + '<Sentence Function="MAIN">例外。</Sentence>',
])
def test_every_sentence_needs_an_exact_known_function(mode, qualifier, body):
    check_failed(passage_frame(mode, "前", qualifier, target=passage_paragraph(body=body)),
                 "PASSAGE_UNAVAILABLE")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("qualifier,body", [("本文", PROVISO), ("ただし書", MAIN)])
def test_requested_function_must_exist(mode, qualifier, body):
    check_failed(passage_frame(mode, "前", qualifier, target=passage_paragraph(body=body)),
                 "PASSAGE_UNAVAILABLE")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("qualifier", QUALIFIERS)
@pytest.mark.parametrize("wrapper", [
    "",
    "<ParagraphSentence/>",
    "<ParagraphSentence>文字だけ。</ParagraphSentence>",
    "<ParagraphSentence><Column>" + MAIN + "</Column></ParagraphSentence>",
    "<ParagraphSentence>" + MAIN + "<Column>" + PROVISO + "</Column></ParagraphSentence>",
    "<ParagraphSentence>" + MAIN + "</ParagraphSentence><ParagraphSentence>" + PROVISO + "</ParagraphSentence>",
    "<Other><ParagraphSentence>" + MAIN + "</ParagraphSentence></Other>",
    MAIN,
])
def test_passage_requires_one_nonempty_direct_sentence_wrapper(mode, qualifier, wrapper):
    target = '<Paragraph Num="1"><ParagraphNum>項</ParagraphNum>' + wrapper + item("1", "事項。") + "</Paragraph>"
    check_failed(passage_frame(mode, "前", qualifier, target=target), "PASSAGE_UNAVAILABLE")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("items", ["", "<Other>" + item("1", "事項。") + "</Other>"])
def test_item_preamble_requires_a_direct_item(mode, items):
    check_failed(passage_frame(mode, "前", "各号列記以外の部分",
                              target=passage_paragraph(items=items)), "PASSAGE_UNAVAILABLE")


@pytest.mark.parametrize("mode", MODES)
def test_item_preamble_does_not_validate_function_or_item_activity(mode):
    target = passage_paragraph(body=MAIN + '<Sentence Function="unknown">別文。</Sentence>',
                               items=item("1", "事項。", attrs=' Hide="true"'))
    check_resolved(passage_frame(mode, "前", "各号列記以外の部分", target=target), (0, 1))


@pytest.mark.parametrize("qualifier", QUALIFIERS)
@pytest.mark.parametrize("paragraphs,reason", [
    ("", "NO_TARGET"),
    (passage_paragraph() + para("2", "別項。"), "AMBIGUOUS_TARGET"),
])
def test_bare_article_requires_exactly_one_direct_paragraph(qualifier, paragraphs, reason):
    check_failed(passage_frame("article", "前", qualifier, target=paragraphs), reason)


@pytest.mark.parametrize("qualifier", QUALIFIERS)
@pytest.mark.parametrize("paragraphs,reason", [
    (passage_paragraph("2"), "NO_TARGET"),
    (passage_paragraph() + passage_paragraph(), "AMBIGUOUS_TARGET"),
])
def test_explicit_paragraph_selection_precedes_passage_checks(qualifier, paragraphs, reason):
    check_failed(passage_frame("article-paragraph", "前", qualifier, target=paragraphs), reason)


@pytest.mark.parametrize("qualifier", QUALIFIERS)
def test_explicit_paragraph_can_select_among_multiple_paragraphs(qualifier):
    target = passage_paragraph() + para("2", "別項。")
    indices = {"本文": (0, 1), "ただし書": (2,), "各号列記以外の部分": (0, 1, 2)}[qualifier]
    check_resolved(passage_frame("article-paragraph", "前", qualifier, target=target), indices)


@pytest.mark.parametrize("qualifier", QUALIFIERS)
@pytest.mark.parametrize("direction", ("前", "次"))
def test_explicit_second_paragraph_is_the_passage_target(qualifier, direction):
    target = para("1", "別項。") + passage_paragraph("2")
    root, owner, first, surface = passage_frame("article-paragraph", direction, qualifier, target=target)
    surface = surface.replace("第一項", "第二項")
    _at(root, owner + (1, 0)).text = surface + "の規定による。"
    indices = {"本文": (0, 1), "ただし書": (2,), "各号列記以外の部分": (0, 1, 2)}[qualifier]
    check_resolved((root, owner, first[:-1] + (2,), surface), indices)


@pytest.mark.parametrize("qualifier", QUALIFIERS)
@pytest.mark.parametrize("origin,reason", [("前項", "NO_TARGET"), ("次項", "NO_TARGET"),
                                             ("前条", "RELATIVE_NOT_CONTIGUOUS"),
                                             ("次条", "RELATIVE_NOT_CONTIGUOUS")])
def test_missing_relative_neighbor_keeps_ordinary_failure(origin, qualifier, reason):
    surface = origin + qualifier
    owner = MP + (0, 1)
    root = law(art("1", para("1", surface + "の規定による。")))
    check_failed((root, owner, None, surface), reason)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("qualifier", QUALIFIERS)
def test_relative_gap_precedes_unavailable_passage(mode, qualifier):
    case = passage_frame(mode, "前", qualifier, target=para("1", "規定。", attrs=' Hide="true"'))
    root, owner, _, _ = case
    _at(root, owner if mode == "paragraph" else owner[:-1]).set("Num", "3")
    check_failed(case, "RELATIVE_NOT_CONTIGUOUS")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("qualifier", QUALIFIERS)
@pytest.mark.parametrize("flag", ("Delete", "Hide"))
def test_inactive_paragraph_precedes_unavailable_passage(mode, qualifier, flag):
    target = passage_paragraph(body="", items="", attrs=f' {flag}="true"')
    check_failed(passage_frame(mode, "前", qualifier, target=target), "INACTIVE_TARGET")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("qualifier", QUALIFIERS)
@pytest.mark.parametrize("flag", ("Delete", "Hide"))
@pytest.mark.parametrize("location", ("paragraph", "wrapper", "sentence"))
def test_selected_passage_and_ancestors_must_be_active(mode, qualifier, flag, location):
    case = passage_frame(mode, "前", qualifier)
    root, _, target, _ = case
    selected = 2 if qualifier == "ただし書" else 0
    path = {"paragraph": target, "wrapper": target + (1,), "sentence": target + (1, selected)}[location]
    _at(root, path).set(flag, " TrUe ")
    check_failed(case, "INACTIVE_TARGET")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("qualifier,hidden,selected", [("本文", 2, (0, 1)), ("ただし書", 0, (2,))])
@pytest.mark.parametrize("flag", ("Delete", "Hide"))
def test_inactive_unselected_sentence_does_not_invalidate_passage(mode, qualifier, hidden, selected, flag):
    case = passage_frame(mode, "前", qualifier)
    root, _, target, _ = case
    _at(root, target + (1, hidden)).set(flag, "true")
    check_resolved(case, selected)


def test_passage_and_ordinary_reference_in_the_same_sentence():
    root = law(art("1", passage_paragraph())
               + art("2", para("1", "この法律第一条第一項の規定により、前条本文の規定による。")))
    owner, target = (1, 1, 1, 1), (1, 1, 0, 1)
    expected = refs(
        ref("R1", owner, "この法律第一条第一項", owner + (1, 0), 0,
            "resolved", targets=tg(target)),
        ref("R2", owner, "前条本文", owner + (1, 0), 17, "resolved",
            targets=(Target(target, (target + (1, 0), target + (1, 1))),)),
    )
    assert extract(root) == expected
    assert_passage_shape(root, expected.references[1])


def test_single_sentence_main_preserves_an_ordinary_reference():
    root = law(art("1", passage_paragraph(body=MAIN))
               + art("2", para("1", "前条本文の規定による。", "前条の規定による。")))
    owner, target = (1, 1, 1, 1), (1, 1, 0, 1)
    assert extract(root) == refs(
        ref("R2", owner, "前条本文", owner + (1, 0), 0, "resolved",
            targets=(Target(target, (target + (1, 0),)),)),
        ref("R2", owner, "前条", owner + (1, 1), 0, "resolved", targets=tg(target[:-1])),
    )


FUNCTION_ORDERS = tuple(values for size in (2, 3)
                        for values in product(("main", "proviso"), repeat=size)
                        if set(values) == {"main", "proviso"})


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("direction", ("前", "次"))
@pytest.mark.parametrize("join", ("", "の"))
def test_passage_partition_and_targets_match_plain_forms(mode, direction, join, record_property):
    generated = 0
    for functions in FUNCTION_ORDERS:
        num = "2" if mode == "paragraph" and direction == "次" else "1"
        body = "".join(f'<Sentence Function="{function}">規定。</Sentence>' for function in functions)
        case = passage_frame(mode, direction, "本文", join=join,
                             target=passage_paragraph(num, body), chapters=True)
        root, owner, target, _ = case
        prefix = direction + ("項" if mode == "paragraph" else "条")
        if mode == "article-paragraph":
            prefix += "第一項"
        expressions = [prefix + join + qualifier for qualifier in QUALIFIERS] + [prefix]
        if mode == "article":
            expressions.append(prefix + "第一項")
        box = _at(root, owner + (1,))
        box.clear()
        for surface in expressions:
            ET.SubElement(box, "Sentence").text = surface + "の規定による。"
        result = extract(root)
        assert result.definitions == result.diagnostics == ()
        assert len(result.references) == len(expressions)
        main, proviso, preamble, plain = result.references[:4]
        for index, (surface, record) in enumerate(zip(expressions, result.references)):
            assert (record.rule_id, record.owner, record.surface, record.evidence.path,
                    record.evidence.start, record.evidence.end) == (
                        "R2", owner, surface, owner + (1, index), 0, len(surface))
        for record in (main, proviso, preamble):
            assert_passage_shape(root, record)
            assert record.targets[0].path == target
        main_paths = main.targets[0].passages
        proviso_paths = proviso.targets[0].passages
        assert set(main_paths).isdisjoint(proviso_paths)
        assert tuple(sorted(main_paths + proviso_paths)) == preamble.targets[0].passages
        assert preamble.targets[0].passages == tuple(target + (1, index) for index in range(len(functions)))
        for qualifier, record in (("本文", main), ("ただし書", proviso)):
            assert record.targets[0].passages == tuple(
                target + (1, index) for index, function in enumerate(functions)
                if function == FUNCTIONS[qualifier])
        if mode == "article":
            assert plain.targets == tg(target[:-1])
            assert result.references[4].targets == tg(target)
        else:
            assert plain.targets == tg(target)
        generated += len(expressions)
    assert len(FUNCTION_ORDERS) == 8
    assert generated == (40 if mode == "article" else 32)
    record_property("generated_expressions", generated)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("direction", ("前", "次"))
@pytest.mark.parametrize("variant", ("plain", "comments", "namespace", "rich", "offset", "inactive-item"))
def test_resolved_passages_are_active_direct_ordered_sentences(mode, direction, variant, record_property):
    for qualifier in QUALIFIERS:
        case = passage_frame(mode, direction, qualifier)
        root, _, target, _ = case
        paragraph = _at(root, target)
        box = _at(root, target + (1,))
        box_index = 1
        if variant == "comments":
            box.insert(0, ET.Comment("ignored"))
            box.insert(2, ET.ProcessingInstruction("ignored", "data"))
        elif variant == "namespace":
            for node in root.iter():
                node.tag = "{urn:synthetic:passages}" + node.tag
                node.attrib = {"{urn:synthetic:passages}" + key: value for key, value in node.attrib.items()}
        elif variant == "rich":
            ET.SubElement(_children(box)[0], "Ruby").text = "注記"
        elif variant == "offset":
            paragraph.insert(0, ET.Element("ParagraphCaption"))
            box_index = 2
        elif variant == "inactive-item":
            _at(root, target + (2,)).set("Hide", "true")
        indices = {"本文": (0, 1), "ただし書": (2,), "各号列記以外の部分": (0, 1, 2)}[qualifier]
        check_resolved(case, indices, box=box_index)
    record_property("generated_expressions", 3)


def _locality_frame():
    host = para("2", "前条本文の規定による。", "次条ただし書の規定による。",
                "前項本文の規定による。", "次項各号列記以外の部分の規定による。",
                "この法律第一条第一項の規定による。", "乙法第三条。",
                "資料（以下「記録」という。）を残す。")
    preamble = "この法律において、次の各号に掲げる用語の意義は、当該各号に定めるところによる。"
    root = law(art("1", passage_paragraph())
               + art("2", passage_paragraph(), host, passage_paragraph("3"))
               + art("3", passage_paragraph())
               + art("4", para("1", preamble, items=item("1", "一列だけ。"))))
    return root, MP + (1, 2)


def test_adding_a_passage_sentence_preserves_all_other_results(record_property):
    baseline_root, owner = _locality_frame()
    baseline = extract(baseline_root)
    assert baseline.definitions and baseline.diagnostics and baseline.references
    assert len(_children(_at(baseline_root, owner + (1,)))) > 1
    for record in baseline.references:
        for target in record.targets or ():
            assert target.path != owner
            if target.passages:
                assert_passage_shape(baseline_root, record)
    generated = 0
    for mode, direction, join, qualifier in product(MODES, ("前", "次"), ("", "の"), QUALIFIERS):
        prefix = direction + ("項" if mode == "paragraph" else "条")
        surface = prefix + ("第一項" if mode == "article-paragraph" else "") + join + qualifier
        root = deepcopy(baseline_root)
        box = _at(root, owner + (1,))
        added_path = owner + (1, len(_children(box)))
        ET.SubElement(box, "Sentence").text = surface + "の規定による。"
        result = extract(root)
        assert result.definitions == baseline.definitions, surface
        assert result.diagnostics == baseline.diagnostics, surface
        assert tuple(record for record in result.references if record.evidence.path != added_path) == baseline.references
        added = [record for record in result.references if record.evidence.path == added_path]
        assert len(added) == 1
        (record,) = added
        assert record.rule_id == "R2" and record.owner == owner and record.surface == surface
        assert record.evidence.start == 0 and record.evidence.end == len(surface)
        assert_passage_shape(root, record)
        generated += 1
    assert generated == 36
    record_property("generated_expressions", generated)


def test_counted_articles_and_passage_bind_roundtrip_and_export(tmp_path):
    main = ('<Chapter Num="1"><ChapterTitle>第一章</ChapterTitle>'
            + art("1", para("1", "総則。"))
            + art("2", passage_paragraph())
            + art("3", para("1", "前二条の規定による。", "前条第一項本文の規定による。"))
            + "</Chapter>")
    source, root, nodes, digests = _compile(tmp_path, ET.tostring(law(main), encoding="unicode"), stem="passages")
    owner, target = (1, 1, 0, 3, 1), (1, 1, 0, 2, 1)
    expected_records = refs(
        ref("R2", owner, "前二条", owner + (1, 0), 0, "resolved", targets=tg((1, 1, 0, 1), (1, 1, 0, 2))),
        ref("R2", owner, "前条第一項本文", owner + (1, 1), 0, "resolved",
            targets=(Target(target, (target + (1, 0), target + (1, 1))),)),
    )
    assert extract(root) == expected_records
    assert_passage_shape(root, expected_records.references[1])
    chapter = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1"
    source_locator = chapter + "/article/article-3/paragraph/paragraph-1"
    first_locator = chapter + "/article/article-1"
    second_locator = chapter + "/article/article-2"
    target_locator = second_locator + "/paragraph/paragraph-1"
    expected = {
        "schema": "jlegal-relations/v1", "ruleset": "1-dev", **digests,
        "definitions": [], "diagnostics": [],
        "references": [
            {"rule_id": "R2", "source": _binding(nodes, source_locator), "surface": "前二条",
             "evidence": {"path": [1, 1, 0, 3, 1, 1, 0], "start": 0, "end": 3},
             "status": "resolved", "targets": [_binding(nodes, first_locator), _binding(nodes, second_locator)]},
            {"rule_id": "R2", "source": _binding(nodes, source_locator), "surface": "前条第一項本文",
             "evidence": {"path": [1, 1, 0, 3, 1, 1, 1], "start": 0, "end": 7},
             "status": "resolved", "targets": [
                 {**_binding(nodes, target_locator), "passages": [[1, 1, 0, 2, 1, 1, 0], [1, 1, 0, 2, 1, 1, 1]]},
             ]},
        ],
    }
    document = build_relations(root, nodes, **digests)
    assert document == expected
    assert parse_relations(relations_bytes(document)) == expected
    artifacts = tmp_path / "passages-corpus"
    bundle = Path(export_okf(artifacts / "corpus.jsonl", artifacts / "manifest.json",
                             tmp_path / "passages-bundle", source=source)["bundle"])
    raw = (bundle / "derived/relations.json").read_bytes()
    assert raw == relations_bytes(expected)
    assert parse_relations(raw) == expected
    assert validate_okf(bundle)["relations"] == {
        "ruleset": "1-dev", "ruleset_provisional": True, "definitions": 0,
        "resolved": 2, "external": 0, "unresolved": 0,
    }
    _assert_bundle_conformance(tmp_path, source, nodes, digests, artifacts, bundle)
