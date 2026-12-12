"""Relative lists and ranges in invented XML, with hand-written records."""

from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from jlegal_okf.legal_okf import export_okf, validate_okf
from jlegal_okf.relations import extract
from jlegal_okf.relations_index import build_relations, parse_relations, relations_bytes

from test_relations_extract import MP, O, S, art, frame, item, law, para, ref, refs, tg
from test_relations_index import _assert_bundle_conformance, _binding, _compile
from test_relations_invariants import assert_resolved_shape


CONNECTORS = ("、", "及び", "又は", "若しくは", "並びに")


def article_frame(surface, paragraphs, *, direction="前", chapters=False):
    target = art("1" if direction == "前" else "2", *paragraphs)
    source = art("2" if direction == "前" else "1", para("1", surface + "の規定による。"))
    first, second = (target, source) if direction == "前" else (source, target)
    if chapters:
        main = ('<Chapter Num="1"><ChapterTitle>第一章</ChapterTitle>' + first + "</Chapter>"
                '<Chapter Num="2"><ChapterTitle>第二章</ChapterTitle>' + second + "</Chapter>")
        target_path = MP + ((0, 1) if direction == "前" else (1, 1))
        owner = MP + ((1, 1, 1) if direction == "前" else (0, 1, 1))
    else:
        main = first + second
        target_path = MP + ((0,) if direction == "前" else (1,))
        owner = MP + ((1, 1) if direction == "前" else (0, 1))
    return law(main), owner, target_path


def paragraph_frame(surface, items, *, direction="前", chapters=False):
    target = para("1" if direction == "前" else "2", "事項。", items=items)
    source = para("2" if direction == "前" else "1", surface + "の規定による。")
    paragraphs = (target, source) if direction == "前" else (source, target)
    main = art("1", *paragraphs)
    base = MP + (0,)
    if chapters:
        main = '<Chapter Num="1"><ChapterTitle>第一章</ChapterTitle>' + main + "</Chapter>"
        base = MP + (0, 1)
    return law(main), base + ((2,) if direction == "前" else (1,)), base + ((1,) if direction == "前" else (2,))


def selected_frame(kind, direction, suffix, *, nums=("1", "2", "3", "4"), attrs=None, chapters=False):
    attrs = attrs or {}
    if kind == "paragraphs":
        surface = direction + "条" + suffix
        paragraphs = [para(num, "事項。", attrs=attrs.get(index, "")) for index, num in enumerate(nums)]
        root, owner, parent = article_frame(surface, paragraphs, direction=direction, chapters=chapters)
        return root, owner, parent, surface, "Paragraph", 1
    items = "".join(item(num, "事項。", attrs=attrs.get(index, "")) for index, num in enumerate(nums))
    if kind == "previous-paragraph":
        surface = direction + "項" + suffix
        root, owner, parent = paragraph_frame(surface, items, direction=direction, chapters=chapters)
    else:
        surface = direction + "条" + ("第一項" if kind == "explicit-paragraph" else "") + suffix
        root, owner, target = article_frame(surface, [para("1", "事項。", items=items)], direction=direction, chapters=chapters)
        parent = target + (1,)
    return root, owner, parent, surface, "Item", 2


def assert_selected(case, indices, *, start=0):
    root, owner, parent, surface, level, offset = case
    expected = ref("R2", owner, surface, owner + (1, 0), start, "resolved",
                   targets=tg(*(parent + (index + offset,) for index in indices)))
    assert extract(root) == refs(expected)
    assert_resolved_shape(root, expected, level=level, parent=parent)


def assert_failed(case, reason):
    root, owner, _, surface, _, _ = case
    assert extract(root) == refs(ref("R2", owner, surface, owner + (1, 0), 0,
                                    "unresolved", reason=reason))


@pytest.mark.parametrize("kind,unit", [("paragraphs", "項"), ("implicit-paragraph", "号"),
                                        ("explicit-paragraph", "号"), ("previous-paragraph", "号")])
@pytest.mark.parametrize("direction", ["前", "次"])
@pytest.mark.parametrize("connector", CONNECTORS)
def test_every_list_connector(kind, unit, direction, connector):
    assert_selected(selected_frame(kind, direction, f"第一{unit}{connector}第三{unit}"), (0, 2))


@pytest.mark.parametrize("kind,unit", [("paragraphs", "項"), ("implicit-paragraph", "号"),
                                        ("explicit-paragraph", "号"), ("previous-paragraph", "号")])
@pytest.mark.parametrize("direction", ["前", "次"])
@pytest.mark.parametrize("suffix,indices", [
    ("第一{u}、第二{u}及び第四{u}", (0, 1, 3)),
    ("第一{u}から第三{u}まで", (0, 1, 2)),
    ("第一{u}及び第二{u}から第四{u}まで", (0, 1, 2, 3)),
    ("第一{u}から第二{u}まで、第四{u}", (0, 1, 3)),
])
def test_three_elements_and_ranges(kind, unit, direction, suffix, indices):
    assert_selected(selected_frame(kind, direction, suffix.format(u=unit)), indices)


@pytest.mark.parametrize("kind", ["implicit-paragraph", "explicit-paragraph", "previous-paragraph"])
@pytest.mark.parametrize("direction", ["前", "次"])
@pytest.mark.parametrize("suffix,indices", [
    ("第一号から第三号まで", (0, 1, 2, 3)),
    ("第二号から第三号まで", (1, 2, 3)),
    ("第二号の二から第三号まで", (2, 3)),
    ("第一号から第二号の二まで", (0, 1, 2)),
    ("第二号の二及び第四号", (2, 4)),
])
def test_branch_items_inside_ranges_and_at_endpoints(kind, direction, suffix, indices):
    assert_selected(selected_frame(kind, direction, suffix, nums=("1", "2", "2_2", "3", "4")), indices)


@pytest.mark.parametrize("direction", ["前", "次"])
@pytest.mark.parametrize("suffix,index", [("第二号", 1), ("第二号の二", 2)])
def test_relative_paragraph_single_item(direction, suffix, index):
    assert_selected(selected_frame("previous-paragraph", direction, suffix, nums=("1", "2", "2_2")), (index,))


@pytest.mark.parametrize("kind", ["implicit-paragraph", "explicit-paragraph", "previous-paragraph"])
@pytest.mark.parametrize("direction", ["前", "次"])
@pytest.mark.parametrize("suffix", ["各号", "の各号"])
def test_each_item_enumerates_document_order(kind, direction, suffix):
    assert_selected(selected_frame(kind, direction, suffix, nums=("3", "1", "2_2", "2")), (0, 1, 2, 3))


@pytest.mark.parametrize("kind,unit", [("paragraphs", "項"), ("implicit-paragraph", "号"),
                                        ("explicit-paragraph", "号"), ("previous-paragraph", "号")])
@pytest.mark.parametrize("direction", ["前", "次"])
def test_nested_chapters_and_list_document_order(kind, unit, direction):
    assert_selected(selected_frame(kind, direction, f"第一{unit}及び第三{unit}",
                                   nums=("3", "1", "2", "4"), chapters=True), (0, 1))


@pytest.mark.parametrize("kind,unit", [("paragraphs", "項"), ("implicit-paragraph", "号"),
                                        ("explicit-paragraph", "号"), ("previous-paragraph", "号")])
@pytest.mark.parametrize("suffix", ["第一{u}及び第八{u}", "第一{u}から第八{u}まで"])
def test_missing_list_member_or_endpoint(kind, unit, suffix):
    assert_failed(selected_frame(kind, "前", suffix.format(u=unit)), "NO_TARGET")


@pytest.mark.parametrize("kind", ["implicit-paragraph", "explicit-paragraph", "previous-paragraph"])
def test_empty_each_item_has_no_target(kind):
    assert_failed(selected_frame(kind, "前", "各号", nums=()), "NO_TARGET")


@pytest.mark.parametrize("kind,unit", [("paragraphs", "項"), ("implicit-paragraph", "号"),
                                        ("explicit-paragraph", "号"), ("previous-paragraph", "号")])
@pytest.mark.parametrize("suffix", ["第一{u}及び第三{u}", "第一{u}から第三{u}まで"])
def test_duplicate_selected_num_is_ambiguous(kind, unit, suffix):
    assert_failed(selected_frame(kind, "前", suffix.format(u=unit), nums=("1", "2", "3", "1")), "AMBIGUOUS_TARGET")


@pytest.mark.parametrize("kind", ["implicit-paragraph", "explicit-paragraph", "previous-paragraph"])
def test_range_middle_number_duplicated_beyond_endpoint_is_ambiguous(kind):
    assert_failed(selected_frame(kind, "前", "第一号から第三号まで", nums=("1", "2", "3", "4", "2")),
                  "AMBIGUOUS_TARGET")


@pytest.mark.parametrize("kind,unit", [("paragraphs", "項"), ("implicit-paragraph", "号"),
                                        ("explicit-paragraph", "号"), ("previous-paragraph", "号")])
@pytest.mark.parametrize("flag", ["Delete", "Hide"])
@pytest.mark.parametrize("inactive_index", [1, 2])
@pytest.mark.parametrize("suffix", ["第一{u}及び第二{u}及び第三{u}", "第一{u}から第三{u}まで"])
def test_inactive_list_or_range_is_not_partly_resolved(kind, unit, flag, inactive_index, suffix):
    assert_failed(selected_frame(kind, "前", suffix.format(u=unit), attrs={inactive_index: f' {flag}="true"'}),
                  "INACTIVE_TARGET")


@pytest.mark.parametrize("kind", ["implicit-paragraph", "explicit-paragraph", "previous-paragraph"])
@pytest.mark.parametrize("flag", ["Delete", "Hide"])
@pytest.mark.parametrize("suffix", ["各号", "の各号"])
def test_inactive_each_item_is_not_partly_resolved(kind, flag, suffix):
    assert_failed(selected_frame(kind, "前", suffix, attrs={1: f' {flag}="true"'}), "INACTIVE_TARGET")


@pytest.mark.parametrize("kind,unit", [("paragraphs", "項"), ("implicit-paragraph", "号"),
                                        ("explicit-paragraph", "号"), ("previous-paragraph", "号")])
@pytest.mark.parametrize("nums", [("1", "3"), ("3", "2", "1"), ("1", "3", "2")])
def test_range_requires_contiguous_document_order(kind, unit, nums):
    assert_failed(selected_frame(kind, "前", f"第一{unit}から第三{unit}まで", nums=nums),
                  "RELATIVE_NOT_CONTIGUOUS")


@pytest.mark.parametrize("kind,unit", [("paragraphs", "項"), ("implicit-paragraph", "号"),
                                        ("explicit-paragraph", "号"), ("previous-paragraph", "号")])
@pytest.mark.parametrize("nums,suffix,reason", [
    (("1", "1", "3"), "第一{u}から第三{u}まで及び第八{u}", "AMBIGUOUS_TARGET"),
    (("1", "3"), "第一{u}から第三{u}まで及び第八{u}", "NO_TARGET"),
    (("1", "3"), "第一{u}から第三{u}まで", "RELATIVE_NOT_CONTIGUOUS"),
    (("1", "2", "3"), "第一{u}から第三{u}まで", "INACTIVE_TARGET"),
])
def test_failure_priority_is_atomic(kind, unit, nums, suffix, reason):
    assert_failed(selected_frame(kind, "前", suffix.format(u=unit), nums=nums, attrs={0: ' Delete="true"'}), reason)


def test_implicit_article_item_list_needs_one_paragraph():
    surface = "前条第一号及び第二号"
    root, owner, _ = article_frame(surface, [para("1", "事項。", items=item("1", "一。") + item("2", "二。")),
                                            para("2", "別項。")])
    assert extract(root) == refs(ref("R2", owner, surface, owner + (1, 0), 0,
                                    "unresolved", reason="AMBIGUOUS_TARGET"))


@pytest.mark.parametrize("suffix", ["各号", "第二号", "第一号及び第二号", "第一号から第三号まで"])
def test_previous_paragraph_from_first_paragraph_has_no_target(suffix):
    owner = MP + (0, 1)
    surface = "前項" + suffix
    root = law(art("1", para("1", surface + "の規定による。")))
    assert extract(root) == refs(ref("R2", owner, surface, owner + (1, 0), 0,
                                    "unresolved", reason="NO_TARGET"))


# Captured from the unchanged extractor before R2 expansion; all fields below
# are hand-written expectations, including the shorter surface before イ.
UNSUPPORTED_CASES = [
    ("前条第三項から第一項まで", "前条第三項から第一項まで", 12),
    ("前条第一項から第一項まで", "前条第一項から第一項まで", 12),
    ("前条第一項及び第一項", "前条第一項及び第一項", 10),
    ("前条第一項から第三項まで及び第二項", "前条第一項から第三項まで及び第二項", 17),
    ("前条第一項から第三項まで及び第二項から第四項まで", "前条第一項から第三項まで及び第二項から第四項まで", 24),
    ("前項第三号から第一号まで", "前項第三号から第一号まで", 12),
    ("前項第一号から第一号まで", "前項第一号から第一号まで", 12),
    ("前項第一号及び第一号", "前項第一号及び第一号", 10),
    ("前項第一号から第三号まで及び第二号", "前項第一号から第三号まで及び第二号", 17),
    ("前項第一号から第三号まで及び第二号から第四号まで", "前項第一号から第三号まで及び第二号から第四号まで", 24),
    ("前条第一項及び第二項第三号", "前条第一項及び第二項第三号", 13),
    ("前条各項各号", "前条各項各号", 6),
    ("前条第一項及び第二項各号", "前条第一項及び第二項各号", 12),
    ("前項第二号イ", "前項第二号", 5),
    ("前条第一項及び第二項ただし書", "前条第一項及び第二項ただし書", 14),
    ("前項第一号及び第二号本文", "前項第一号及び第二号本文", 12),
    ("前条第一項各号ただし書", "前条第一項各号ただし書", 11),
    ("前条第一項、次条第一項", "前条第一項、次条第一項", 11),
    ("次条第一項及び第八条第一項", "次条第一項及び第八条第一項", 13),
    ("前条第一項及び第二項の第三号", "前条第一項及び第二項", 10),
]


@pytest.mark.parametrize("text,surface,end", UNSUPPORTED_CASES)
def test_unsupported_forms_preserve_full_records(text, surface, end):
    expected = ref("U2", O, surface, S, 0, "unresolved", reason="UNSUPPORTED_FORM")
    assert expected.evidence.end == end
    assert extract(frame(text + "の規定による。")) == refs(expected)


@pytest.mark.parametrize("text,expected", [
    ("前項第一号及び第二号の各号", refs(
        ref("U2", O, "前項第一号及び第二号", S, 0, "unresolved", reason="UNSUPPORTED_FORM"),
        ref("U2", O, "の各号の規定による", S, 10, "unresolved", reason="UNSUPPORTED_FORM"),
    )),
    ("前条第一項第一号及び第二号の各号", refs(
        ref("U2", O, "前条第一項第一号及び第二号", S, 0, "unresolved", reason="UNSUPPORTED_FORM"),
        ref("U2", O, "の各号の規定による", S, 13, "unresolved", reason="UNSUPPORTED_FORM"),
    )),
    ("前項第一号の各号", refs(
        ref("U2", O, "前項第一号", S, 0, "unresolved", reason="UNSUPPORTED_FORM"),
        ref("U2", O, "の各号の規定による", S, 5, "unresolved", reason="UNSUPPORTED_FORM"),
    )),
])
def test_unsupported_each_item_suffix_preserves_separate_records(text, expected):
    assert extract(frame(text + "の規定による。")) == expected


def test_list_without_relative_origin_has_no_reference():
    assert extract(frame("第一項及び第二項の規定による。")) == refs()


def test_another_reference_in_same_sentence_is_preserved():
    sentence = "この法律第一条第一項の規定により、前条第一項及び第二項の規定による。"
    root = frame(sentence)
    result = extract(root)
    assert result == refs(
        ref("R1", O, "この法律第一条第一項", S, 0, "resolved", targets=tg(MP + (0, 1))),
        ref("R2", O, "前条第一項及び第二項", S, 17, "resolved", targets=tg(MP + (1, 1), MP + (1, 2))),
    )
    assert_resolved_shape(root, result.references[0], level="Paragraph", parent=MP + (0,))
    assert_resolved_shape(root, result.references[1], level="Paragraph", parent=MP + (1,))


def test_lists_bind_all_target_ids_roundtrip_and_export(tmp_path):
    paragraphs = [para(str(number), "事項。") for number in (1, 2, 3, 4)]
    items = item("1", "一。") + item("2", "二。") + item("2_2", "二の二。") + item("3", "三。")
    paragraphs[0] = para("1", "事項。", items=items)
    main = ('<Chapter Num="1"><ChapterTitle>第一章</ChapterTitle>'
            + art("1", *paragraphs)
            + art("2", para("1", "前条第一項及び第二項から第四項までの規定による。",
                             "前条第一項第一号から第三号までの規定による。")) + "</Chapter>")
    xml = ET.tostring(law(main), encoding="unicode")
    source, root, nodes, digests = _compile(tmp_path, xml, stem="lists")
    owner = (1, 1, 0, 2, 1)
    a1 = (1, 1, 0, 1)
    p1 = a1 + (1,)
    raw_records = (
        ref("R2", owner, "前条第一項及び第二項から第四項まで", owner + (1, 0), 0, "resolved",
            targets=tg(a1 + (1,), a1 + (2,), a1 + (3,), a1 + (4,))),
        ref("R2", owner, "前条第一項第一号から第三号まで", owner + (1, 1), 0, "resolved",
            targets=tg(p1 + (2,), p1 + (3,), p1 + (4,), p1 + (5,))),
    )
    assert extract(root) == refs(*raw_records)
    assert_resolved_shape(root, raw_records[0], level="Paragraph", parent=a1)
    assert_resolved_shape(root, raw_records[1], level="Item", parent=p1)
    chapter = "/law/root/main_provision/u-193b76a67d162091-lawbody-1-mainprovision-1/chapter/chapter-1"
    source_locator = chapter + "/article/article-2/paragraph/paragraph-1"
    article_locator = chapter + "/article/article-1"
    paragraph_locators = [article_locator + "/paragraph/paragraph-" + number for number in ("1", "2", "3", "4")]
    item_locators = [paragraph_locators[0] + "/item/item-" + number for number in ("1", "2", "2-2", "3")]
    expected = {
        "schema": "jlegal-relations/v1", "ruleset": "1-dev", **digests,
        "definitions": [], "diagnostics": [],
        "references": [
            {"rule_id": "R2", "source": _binding(nodes, source_locator),
             "surface": "前条第一項及び第二項から第四項まで",
             "evidence": {"path": [1, 1, 0, 2, 1, 1, 0], "start": 0, "end": 17},
             "status": "resolved", "targets": [_binding(nodes, locator) for locator in paragraph_locators]},
            {"rule_id": "R2", "source": _binding(nodes, source_locator),
             "surface": "前条第一項第一号から第三号まで",
             "evidence": {"path": [1, 1, 0, 2, 1, 1, 1], "start": 0, "end": 15},
             "status": "resolved", "targets": [_binding(nodes, locator) for locator in item_locators]},
        ],
    }
    document = build_relations(root, nodes, **digests)
    assert document == expected
    assert parse_relations(relations_bytes(document)) == expected
    artifacts = tmp_path / "lists-corpus"
    bundle = Path(export_okf(artifacts / "corpus.jsonl", artifacts / "manifest.json",
                             tmp_path / "lists-bundle", source=source)["bundle"])
    raw = (bundle / "derived/relations.json").read_bytes()
    assert raw == relations_bytes(expected)
    assert parse_relations(raw) == expected
    assert validate_okf(bundle)["relations"] == {
        "ruleset": "1-dev", "ruleset_provisional": True, "definitions": 0,
        "resolved": 2, "external": 0, "unresolved": 0,
    }
    _assert_bundle_conformance(tmp_path, source, nodes, digests, artifacts, bundle)
