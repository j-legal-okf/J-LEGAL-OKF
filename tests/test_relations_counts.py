"""Previous-count and previous-all relations in invented XML only."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import xml.etree.ElementTree as ET

import pytest

from jlegal_okf.relations import extract
from test_relations_extract import MP, art, item, law, para, ref, refs, tg


UNITS = {"Article": "条", "Paragraph": "項", "Item": "号"}
NUMERALS = ((2, "二"), (2, "2"), (2, "２"), (3, "三"), (3, "3"), (3, "３"))
PRIORITY = ("AMBIGUOUS_TARGET", "NO_TARGET", "RELATIVE_NOT_CONTIGUOUS", "INACTIVE_TARGET")


@dataclass
class CountCase:
    root: ET.Element
    owner: tuple[int, ...]
    origins: tuple[tuple[int, ...], ...]
    origin: int
    surface: str
    level: str


def _at(root, path):
    for index in path:
        children = [child for child in root if isinstance(child.tag, str)]
        assert 0 <= index < len(children), path
        root = children[index]
    return root


def count_frame(level, surface, *, nums=("1", "2", "3", "4", "5", "6"),
                origin=4, attrs=None, direct=False, chapters=False, item_host=False):
    attrs = attrs or {}
    sentences = [surface + "の規定による。" if index == origin else "事項。"
                 for index in range(len(nums))]
    if level == "Article":
        articles = [art(number, para("1", sentence), attrs=attrs.get(index, ""))
                    for index, (number, sentence) in enumerate(zip(nums, sentences))]
        if chapters:
            main = "".join(f'<Chapter Num="{index + 1}"><ChapterTitle>章</ChapterTitle>'
                           + article + "</Chapter>" for index, article in enumerate(articles))
            paths = tuple(MP + (index, 1) for index in range(len(nums)))
        else:
            main = "".join(articles)
            paths = tuple(MP + (index,) for index in range(len(nums)))
        owner = paths[origin] + (1,)
    elif level == "Paragraph":
        paragraphs = [para(number, "柱書。" if item_host and index == origin else sentence,
                           items=item("1", sentence) if item_host and index == origin else "",
                           attrs=attrs.get(index, ""))
                      for index, (number, sentence) in enumerate(zip(nums, sentences))]
        main = "".join(paragraphs) if direct else art("1", *paragraphs)
        parent, offset = (MP, 0) if direct else (MP + (0,), 1)
        paths = tuple(parent + (index + offset,) for index in range(len(nums)))
        owner = paths[origin] + (2,) if item_host else paths[origin]
    else:
        assert level == "Item"
        items = "".join(item(number, sentence, attrs=attrs.get(index, ""))
                        for index, (number, sentence) in enumerate(zip(nums, sentences)))
        main = art("1", items) if direct else art("1", para("1", "柱書。", items=items))
        parent, offset = (MP + (0,), 1) if direct else (MP + (0, 1), 2)
        paths = tuple(parent + (index + offset,) for index in range(len(nums)))
        owner = paths[origin]
    return CountCase(law(main), owner, paths, origin, surface, level)


def assert_shape(root, record, level):
    """Validate paths and ancestry independently of production tree helpers."""
    assert record.status == "resolved"
    assert record.reason is record.citation is None
    assert record.targets
    paths = [target.path for target in record.targets]
    assert paths == sorted(set(paths))
    for target in record.targets:
        assert target.passages == ()
        assert _at(root, target.path).tag == level
        for length in range(len(target.path) + 1):
            ancestor = _at(root, target.path[:length])
            assert all(ancestor.get(flag, "").strip().lower() != "true" for flag in ("Delete", "Hide"))
    if level != "Article":
        assert len({path[:-1] for path in paths}) == 1


def assert_case(case, indices=None, *, reason=None, start=0):
    expected = ref("R2", case.owner, case.surface, case.owner + (1, 0), start,
                   "unresolved" if reason else "resolved", reason=reason,
                   targets=None if reason else tg(*(case.origins[index] for index in indices)))
    assert extract(case.root) == refs(expected)
    if reason is None:
        assert_shape(case.root, expected, case.level)
    return expected


@pytest.mark.parametrize("level", UNITS)
@pytest.mark.parametrize("count,numeral", NUMERALS)
def test_count_numerals_select_only_the_previous_window(level, count, numeral):
    case = count_frame(level, "前" + numeral + UNITS[level])
    assert_case(case, range(case.origin - count, case.origin))


@pytest.mark.parametrize("count,numeral", NUMERALS)
def test_count_articles_follow_document_order_across_chapters(count, numeral):
    case = count_frame("Article", "前" + numeral + "条", chapters=True)
    assert_case(case, range(case.origin - count, case.origin))


@pytest.mark.parametrize("level,nums", [
    ("Article", ("1", "2", "3", "3_2", "4", "5")),
    ("Item", ("1", "2", "2_2", "3", "4", "5")),
])
def test_count_branch_numbers_are_siblings(level, nums):
    origin = 5 if level == "Article" else 4
    assert_case(count_frame(level, "前三" + UNITS[level], nums=nums, origin=origin), range(origin - 3, origin))


@pytest.mark.parametrize("level", UNITS)
@pytest.mark.parametrize("origin", [0, 1])
def test_too_few_previous_siblings(level, origin):
    reason = "RELATIVE_NOT_CONTIGUOUS" if level == "Article" else "NO_TARGET"
    assert_case(count_frame(level, "前二" + UNITS[level], origin=origin), reason=reason)


@pytest.mark.parametrize("level", UNITS)
@pytest.mark.parametrize("nums,origin,indices,reason", [
    (("1", "2", "4", "5"), 3, None, "RELATIVE_NOT_CONTIGUOUS"),
    (("1", "2", "4"), 2, None, "RELATIVE_NOT_CONTIGUOUS"),
    (("1", "4", "5", "6"), 3, (1, 2), None),
    (("3", "2", "1"), 2, None, "RELATIVE_NOT_CONTIGUOUS"),
    (("1", None, "3", "4"), 3, None, "RELATIVE_NOT_CONTIGUOUS"),
    (("1", "2", None), 2, None, "RELATIVE_NOT_CONTIGUOUS"),
    ((None, "2", "3", "4", "5"), 3, (1, 2), None),
    (("1", "2", "3", "4", None), 3, (1, 2), None),
    (("1", "0002", "3"), 2, None, "RELATIVE_NOT_CONTIGUOUS"),
    (("1", "2-2", "3"), 2, None, "RELATIVE_NOT_CONTIGUOUS"),
])
def test_count_adjacency_includes_origin_but_not_outside_window(level, nums, origin, indices, reason):
    assert_case(count_frame(level, "前二" + UNITS[level], nums=nums, origin=origin), indices, reason=reason)


@pytest.mark.parametrize("nums", [("2", "2_2", "3"), ("2_2", "2_3", "3"), ("1", "1_2_2", "2")])
def test_paragraph_count_rejects_branch_numbers(nums):
    assert_case(count_frame("Paragraph", "前二項", nums=nums, origin=2), reason="RELATIVE_NOT_CONTIGUOUS")


@pytest.mark.parametrize("level", UNITS)
@pytest.mark.parametrize("nums,origin,reason", [
    (("1", "1", "2"), 2, "AMBIGUOUS_TARGET"),
    (("2", "2", "3", "4"), 3, "AMBIGUOUS_TARGET"),
    (("1", "2", "3", "4", "2"), 3, "AMBIGUOUS_TARGET"),
    (("1", "1", "3", "4", "5"), 4, None),
    (("1", "2", "3", "4", "5", "5"), 3, None),
])
def test_selected_duplicates_are_checked_over_all_siblings(level, nums, origin, reason):
    assert_case(count_frame(level, "前二" + UNITS[level], nums=nums, origin=origin),
                range(origin - 2, origin), reason=reason)


@pytest.mark.parametrize("level", UNITS)
@pytest.mark.parametrize("flag", ["Delete", "Hide"])
@pytest.mark.parametrize("position", [0, 1, 2, 4])
def test_count_inactive_members_are_not_skipped(level, flag, position):
    case = count_frame(level, "前二" + UNITS[level], origin=3, attrs={position: f' {flag}="true"'})
    assert_case(case, (1, 2), reason="INACTIVE_TARGET" if position in (1, 2) else None)


@pytest.mark.parametrize("level", UNITS)
@pytest.mark.parametrize("nums,origin,reason", [
    (("1", "1", "4"), 2, "AMBIGUOUS_TARGET"),
    ((None, "2", "4", "2"), 2, "AMBIGUOUS_TARGET"),
    (("1", "3", "4"), 2, "RELATIVE_NOT_CONTIGUOUS"),
    (("1", "2", "3"), 2, "INACTIVE_TARGET"),
])
def test_count_failure_priority_is_atomic(level, nums, origin, reason):
    assert_case(count_frame(level, "前二" + UNITS[level], nums=nums, origin=origin,
                            attrs={0: ' Delete="true"'}), reason=reason)


@pytest.mark.parametrize("level", ["Paragraph", "Item"])
@pytest.mark.parametrize("surface", ["count", "all"])
def test_actual_parent_can_be_main_provision_or_article(level, surface):
    expression = "前二" + UNITS[level] if surface == "count" else "前各" + UNITS[level]
    case = count_frame(level, expression, direct=True, origin=3)
    assert_case(case, (1, 2) if surface == "count" else (0, 1, 2))


@pytest.mark.parametrize("surface,indices", [("前二項", (1, 2)), ("前各項", (0, 1, 2))])
def test_paragraph_origin_is_nearest_ancestor_of_item_owner(surface, indices):
    assert_case(count_frame("Paragraph", surface, item_host=True, origin=3), indices)


@pytest.mark.parametrize("level", ["Paragraph", "Item"])
@pytest.mark.parametrize("form", ["count", "all"])
def test_siblings_with_other_parents_do_not_join_selection_or_create_duplicates(level, form):
    surface = ("前二" if form == "count" else "前各") + UNITS[level]
    case = count_frame(level, surface, origin=3)
    if level == "Paragraph":
        _at(case.root, MP).append(ET.fromstring(art("2", para("1", "別項。"), para("2", "別項。"))))
    else:
        _at(case.root, MP + (0,)).append(ET.fromstring(para("2", "別項。", items=item("1", "別号。") + item("2", "別号。"))))
    assert_case(case, (1, 2) if form == "count" else (0, 1, 2))


@pytest.mark.parametrize("flag", ["Delete", "Hide"])
def test_count_article_inactive_ancestor_makes_whole_target_inactive(flag):
    case = count_frame("Article", "前二条", origin=3, chapters=True)
    _at(case.root, MP + (1,)).set(flag, "true")
    assert_case(case, reason="INACTIVE_TARGET")


@pytest.mark.parametrize("surface", ["前二号", "前各号"])
def test_item_origin_is_not_inferred_from_paragraph_children(surface):
    root = law(art("1", para("1", surface + "の規定による。", items=item("1", "一。") + item("2", "二。"))))
    owner = MP + (0, 1)
    assert extract(root) == refs(ref("R2", owner, surface, owner + (1, 0), 0, "unresolved", reason="NO_TARGET"))


@pytest.mark.parametrize("surface", ["前二条", "前二項", "前各項"])
def test_absent_origin_has_no_target(surface):
    main = para("1", surface + "の規定による。") if surface.endswith("条") else art("1", item("1", surface + "の規定による。"))
    owner = MP + (0,) if surface.endswith("条") else MP + (0, 1)
    assert extract(law(main)) == refs(ref("R2", owner, surface, owner + (1, 0), 0, "unresolved", reason="NO_TARGET"))


@pytest.mark.parametrize("level", ["Paragraph", "Item"])
@pytest.mark.parametrize("nums,origin,indices,reason", [
    (("1", "2", "3", "4"), 0, None, "NO_TARGET"),
    (("1", "2", "3", "4"), 1, (0,), None),
    (("3", "1", "2_2", "7", "9"), 4, (0, 1, 2, 3), None),
    (("1", "2", "4"), 2, (0, 1), None),
    (("1", "2", None), 2, (0, 1), None),
    (("1", None, "3", "4"), 2, None, "NO_TARGET"),
    (("1", "0002", "3", "4"), 2, None, "NO_TARGET"),
    (("1", "2-2", "3", "4"), 2, None, "NO_TARGET"),
    (("1", "2", "3", None), 2, (0, 1), None),
    (("1", "2", "3", "1"), 2, None, "AMBIGUOUS_TARGET"),
    (("1", "1", "2"), 2, None, "AMBIGUOUS_TARGET"),
    (("1", "2", "3", "4", "4"), 2, (0, 1), None),
])
def test_all_previous_selects_document_order_without_adjacency(level, nums, origin, indices, reason):
    assert_case(count_frame(level, "前各" + UNITS[level], nums=nums, origin=origin), indices, reason=reason)


@pytest.mark.parametrize("level", ["Paragraph", "Item"])
@pytest.mark.parametrize("flag", ["Delete", "Hide"])
@pytest.mark.parametrize("position", [0, 1, 3])
def test_all_previous_inactive_members_are_not_skipped(level, flag, position):
    assert_case(count_frame(level, "前各" + UNITS[level], origin=2, attrs={position: f' {flag}="true"'}),
                (0, 1), reason="INACTIVE_TARGET" if position < 2 else None)


@pytest.mark.parametrize("level", ["Paragraph", "Item"])
@pytest.mark.parametrize("nums,reason", [
    (("1", None, "1", "4"), "AMBIGUOUS_TARGET"),
    ((None, "2", "3", "4"), "NO_TARGET"),
    (("1", "3", "5", "7"), "INACTIVE_TARGET"),
])
def test_all_previous_failure_priority_is_atomic(level, nums, reason):
    assert_case(count_frame(level, "前各" + UNITS[level], nums=nums, origin=3,
                            attrs={0: ' Hide="true"'}), reason=reason)


def test_repeated_count_records_preserve_non_bmp_evidence_offsets():
    case = count_frame("Paragraph", "前二項", origin=3)
    text = "𠮷、前二項の規定による。前二項の規定による。"
    _at(case.root, case.owner + (1, 0)).text = text
    expected = tuple(ref("R2", case.owner, "前二項", case.owner + (1, 0), start,
                         "resolved", targets=tg(case.origins[1], case.origins[2])) for start in (2, 12))
    assert extract(case.root) == refs(*expected)
    for record in expected:
        assert text[record.evidence.start:record.evidence.end] == record.surface
        assert_shape(case.root, record, "Paragraph")


VARIANTS = (("active", None),) + tuple((kind, index) for kind in ("deleted", "hidden", "missing") for index in range(7))


def variant_case(level, surface, origin, variant):
    kind, position = variant
    nums = [str(number) for number in range(1, 8)]
    attrs = {}
    if kind == "missing":
        nums[position] = None
    elif kind in {"deleted", "hidden"}:
        attrs[position] = ' Delete="true"' if kind == "deleted" else ' Hide="true"'
    case = count_frame(level, surface, nums=nums, origin=origin, attrs=attrs)
    # Each comparison has its own source. Clear only that source's flags;
    # a target flag remains visible when another sibling is the source.
    source = _at(case.root, case.origins[origin])
    for flag in ("Delete", "Hide"):
        source.attrib.pop(flag, None)
    return case


def one_record(case):
    result = extract(case.root)
    assert result.definitions == result.diagnostics == ()
    assert len(result.references) == 1
    (record,) = result.references
    assert record.rule_id == "R2"
    assert record.owner == case.owner
    assert record.surface == case.surface
    assert record.evidence.path == case.owner + (1, 0)
    assert record.evidence.start == 0
    assert record.evidence.end == len(case.surface)
    if record.status == "resolved":
        assert_shape(case.root, record, case.level)
    return record


@pytest.mark.parametrize("level", UNITS)
@pytest.mark.parametrize("variant", VARIANTS)
def test_count_is_union_of_independent_single_backward_steps(level, variant, record_property):
    expressions = 0
    for origin in range(7):
        for count in range(2, 8):
            case = variant_case(level, f"前{count}" + UNITS[level], origin, variant)
            actual = one_record(case)
            singles = []
            for step in range(min(count, origin + 1)):
                source = variant_case(level, "前" + UNITS[level], origin - step, variant)
                singles.append(one_record(source))
            reasons = {record.reason for record in singles if record.status != "resolved"}
            if reasons:
                assert reasons <= set(PRIORITY)
                reason = next(reason for reason in PRIORITY if reason in reasons)
                assert actual == ref("R2", case.owner, case.surface, case.owner + (1, 0), 0,
                                     "unresolved", reason=reason)
            else:
                paths = sorted({target.path for record in singles for target in record.targets})
                assert actual == ref("R2", case.owner, case.surface, case.owner + (1, 0), 0,
                                     "resolved", targets=tg(*paths))
            expressions += 1 + len(singles)
    assert expressions == 175
    record_property("generated_expressions", expressions)


@pytest.mark.parametrize("level", ["Paragraph", "Item"])
@pytest.mark.parametrize("variant", [value for value in VARIANTS if value[0] != "missing"])
def test_all_previous_equals_count_for_consecutive_predecessors(level, variant, record_property):
    for origin in range(2, 7):
        all_case = variant_case(level, "前各" + UNITS[level], origin, variant)
        count_case = variant_case(level, f"前{origin}" + UNITS[level], origin, variant)
        all_record, count_record = one_record(all_case), one_record(count_case)
        assert (all_record.status, all_record.reason, all_record.targets, all_record.citation) == (
            count_record.status, count_record.reason, count_record.targets, count_record.citation)
    record_property("generated_expressions", 10)


@pytest.mark.parametrize("level", ["Paragraph", "Item"])
def test_gap_is_counterexample_to_all_previous_count_equivalence(level):
    nums = ("1", "2", "4")
    assert_case(count_frame(level, "前各" + UNITS[level], nums=nums, origin=2), (0, 1))
    assert_case(count_frame(level, "前二" + UNITS[level], nums=nums, origin=2), reason="RELATIVE_NOT_CONTIGUOUS")


def enumeration_case(case, surface):
    root = deepcopy(case.root)
    _at(root, case.owner + (1, 0)).text = "事項。"
    _at(root, MP).append(ET.fromstring(art("2", para("1", surface + "の規定による。"))))
    return CountCase(root, MP + (1, 1), case.origins, case.origin, surface, "Paragraph")


@pytest.mark.parametrize("variant", ["active", "deleted", "hidden", "duplicate-before", "duplicate-after"])
def test_count_paragraphs_equals_enumeration_from_next_article(variant, record_property):
    expressions = 0
    for origin in range(2, 6):
        for count in range(2, origin + 1):
            first = origin - count
            if variant == "duplicate-before" and first == 0:
                continue
            nums = [str(number) for number in range(1, 8)]
            attrs = {}
            if variant == "deleted":
                attrs[first] = ' Delete="true"'
            elif variant == "hidden":
                attrs[origin - 1] = ' Hide="true"'
            elif variant == "duplicate-before":
                nums[0] = nums[first]
            elif variant == "duplicate-after":
                nums[-1] = nums[first]
            case = count_frame("Paragraph", f"前{count}項", nums=nums, origin=origin, attrs=attrs)
            surface = "前条" + "及び".join(f"第{nums[index]}項" for index in range(first, origin))
            explicit = enumeration_case(case, surface)
            count_record, list_record = one_record(case), one_record(explicit)
            assert (count_record.status, count_record.reason, count_record.targets) == (
                list_record.status, list_record.reason, list_record.targets)
            reason = ("AMBIGUOUS_TARGET" if variant.startswith("duplicate") else
                      "INACTIVE_TARGET" if variant in {"deleted", "hidden"} else None)
            assert_case(case, range(first, origin), reason=reason)
            assert_case(explicit, range(first, origin), reason=reason)
            expressions += 2
    assert expressions == (12 if variant == "duplicate-before" else 20)
    record_property("generated_expressions", expressions)


def test_gap_is_counterexample_to_count_enumeration_equivalence():
    case = count_frame("Paragraph", "前二項", nums=("1", "2", "4"), origin=2)
    assert_case(case, reason="RELATIVE_NOT_CONTIGUOUS")
    assert_case(enumeration_case(case, "前条第一項及び第二項"), (0, 1))


def test_duplicate_inside_window_has_hand_written_count_and_enumeration_results():
    case = count_frame("Paragraph", "前三項", nums=("1", "1", "2", "3"), origin=3)
    assert_case(case, reason="AMBIGUOUS_TARGET")
    explicit = enumeration_case(case, "前条第一項及び第一項及び第二項")
    assert extract(explicit.root) == refs(ref("U2", explicit.owner, explicit.surface,
                                             explicit.owner + (1, 0), 0, "unresolved", reason="UNSUPPORTED_FORM"))


def locality_frame(host):
    preamble = "この法律において、次の各号に掲げる用語の意義は、当該各号に定めるところによる。"
    definitions = art("1", para("1", "甲（以下この項において「乙語」という。）。"),
                      para("2", preamble, items=item("1", "一列だけ。")))
    sentences = ("前条の規定による。", "この法律第一条の規定による。", "乙法第三条。",
                 "同法第三条。", "前条ただし書の規定による。")
    items = item("1", "一。") + item("2", "二。") + item("3", *(sentences if host == "Item" else ("三。",)))
    paragraph_sentences = sentences if host == "Paragraph" else ("柱書。",)
    root = law(definitions + art("2", para("1", "規定。"))
               + art("3", para("1", "一項。"), para("2", "二項。"), para("3", *paragraph_sentences, items=items)))
    return root, MP + ((2, 3) if host == "Paragraph" else (2, 3, 4))


@pytest.mark.parametrize("host", ["Paragraph", "Item"])
def test_adding_count_or_all_to_last_sentence_preserves_other_results(host, record_property):
    baseline_root, owner = locality_frame(host)
    baseline = extract(baseline_root)
    assert baseline.definitions and baseline.diagnostics and baseline.references
    assert all(record.owner != owner for record in baseline.definitions)
    expressions = [("前" + numeral + unit, level, count)
                   for level, unit in UNITS.items() for count, numeral in NUMERALS]
    expressions.extend(("前各" + UNITS[level], level, 2) for level in ("Paragraph", "Item"))
    paths = {"Article": (MP + (0,), MP + (1,)),
             "Paragraph": (MP + (2, 1), MP + (2, 2)),
             "Item": (MP + (2, 3, 2), MP + (2, 3, 3))}
    for surface, level, count in expressions:
        root = deepcopy(baseline_root)
        box = _at(root, owner + (1,))
        added_path = owner + (1, len(box))
        ET.SubElement(box, "Sentence").text = surface + "の規定による。"
        actual = extract(root)
        assert actual.definitions == baseline.definitions
        assert actual.diagnostics == baseline.diagnostics
        assert tuple(record for record in actual.references if record.evidence.path != added_path) == baseline.references
        reason = ("RELATIVE_NOT_CONTIGUOUS" if level == "Article" else "NO_TARGET") if count == 3 else None
        if host == "Paragraph" and level == "Item":
            reason = "NO_TARGET"
        expected = ref("R2", owner, surface, added_path, 0, "unresolved" if reason else "resolved",
                       reason=reason, targets=None if reason else tg(*paths[level]))
        assert tuple(record for record in actual.references if record.evidence.path == added_path) == (expected,)
        for record in actual.references:
            if record.status == "resolved":
                assert_shape(root, record, _at(root, record.targets[0].path).tag)
    record_property("generated_expressions", len(expressions))
