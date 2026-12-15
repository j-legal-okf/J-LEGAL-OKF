"""Deterministic metamorphic properties for relative lists and ranges."""

from __future__ import annotations

from copy import deepcopy
from itertools import combinations, permutations, product
from math import perm
import xml.etree.ElementTree as ET

import pytest

from jlegal_okf.relations import extract
from test_relations_extract import MP, art, item, law, para, ref, tg


SEPARATORS = ("、", "及び", "又は", "若しくは", "並びに")
PARAGRAPH_NUMBERS = ("1", "2", "3", "4")
ITEM_NUMBERS = ("1", "2", "2_2", "3", "4")
MODES = ("article-paragraph", "article-item", "paragraph-item")
VARIANTS = (
    "active", "deleted", "hidden", "missing-number", "duplicate-number",
    "mixed-errors", "ancestor-inactive", "origin-gap",
)
REASON_PRIORITY = (
    "AMBIGUOUS_TARGET", "NO_TARGET", "RELATIVE_NOT_CONTIGUOUS", "INACTIVE_TARGET",
)


def _children(element):
    return [child for child in element if isinstance(child.tag, str)]


def _at(root, path):
    current = root
    for index in path:
        children = _children(current)
        assert 0 <= index < len(children), path
        current = children[index]
    return current


def assert_resolved_shape(root, record, *, level, parent):
    """Check target structure independently of the extractor's tree helpers."""
    assert record.status == "resolved"
    assert record.reason is None
    assert record.citation is None
    assert record.targets
    assert level in {"Paragraph", "Item"}
    expected_parent = _at(root, parent)
    previous_index = -1
    for target in record.targets:
        assert target.passages == ()
        assert target.path[:-1] == parent
        node = _at(root, target.path)
        assert node.tag.rsplit("}", 1)[-1] == level
        assert _children(expected_parent)[target.path[-1]] is node
        assert target.path[-1] > previous_index
        previous_index = target.path[-1]
        for length in range(len(target.path) + 1):
            ancestor = _at(root, target.path[:length])
            for name, value in ancestor.attrib.items():
                if name.rsplit("}", 1)[-1] in {"Delete", "Hide"}:
                    assert value.strip().lower() != "true"


def _frame(mode, variant):
    items = "".join(item(number, "事項。") for number in ITEM_NUMBERS)
    target = art("1", *(para(number, "規定。", items=items if number == "2" else "")
                        for number in PARAGRAPH_NUMBERS))
    root = law(target + art("2", para("1", "参照。")))
    article_path = MP + (0,)
    if mode == "article-paragraph":
        level, parent, owner = "Paragraph", article_path, MP + (1, 1)
    elif mode == "article-item":
        level, parent, owner = "Item", article_path + (2,), MP + (1, 1)
    else:
        level, parent, owner = "Item", article_path + (2,), article_path + (3,)
    candidates = [child for child in _at(root, parent) if child.tag == level]
    by_num = {child.get("Num"): child for child in candidates}
    if variant == "deleted":
        by_num["2"].set("Delete", "true")
    elif variant == "hidden":
        by_num["3"].set("Hide", "true")
    elif variant == "missing-number":
        del by_num["3"].attrib["Num"]
    elif variant == "duplicate-number":
        _at(root, parent).append(deepcopy(by_num["2"]))
    elif variant == "mixed-errors":
        _at(root, parent).append(deepcopy(by_num["2"]))
        del by_num["3"].attrib["Num"]
        by_num["1"].set("Hide", "true")
    elif variant == "ancestor-inactive":
        _at(root, parent).set("Delete", "true")
    elif variant == "origin-gap":
        _at(root, owner if mode == "paragraph-item" else MP + (1,)).set("Num", "4")
    else:
        assert variant == "active"
    box = _at(root, owner + (1,))
    box.clear()
    return root, level, parent, owner


def _prefix(mode):
    return {
        "article-paragraph": "前条",
        "article-item": "前条第二項",
        "paragraph-item": "前項",
    }[mode]


def _member(mode, number):
    digits = {"1": "一", "2": "二", "3": "三", "4": "四"}
    first, *branches = number.split("_")
    level = "項" if mode == "article-paragraph" else "号"
    return "第" + digits[first] + level + "".join("の" + digits[value] for value in branches)


def _enumerations(mode, numbers):
    for size in (2, 3):
        for members in permutations(numbers, size):
            for separators in product(SEPARATORS, repeat=size - 1):
                body = _member(mode, members[0])
                body += "".join(separator + _member(mode, number)
                                for separator, number in zip(separators, members[1:]))
                yield _prefix(mode) + body, members


def _enumeration_count(numbers):
    return sum(perm(len(numbers), size) * len(SEPARATORS) ** (size - 1) for size in (2, 3))


def _present_numbers(root, parent, level):
    return tuple(dict.fromkeys(child.get("Num") for child in _at(root, parent)
                               if child.tag == level and child.get("Num") is not None))


def _records(root, owner, expressions):
    box = _at(root, owner + (1,))
    box.clear()
    for expression in expressions:
        ET.SubElement(box, "Sentence").text = expression + "の規定による。"
    result = extract(root)
    assert result.definitions == ()
    assert result.diagnostics == ()
    assert len(result.references) == len(expressions)
    for index, (expression, record) in enumerate(zip(expressions, result.references)):
        assert record.rule_id == "R2", expression
        assert record.owner == owner
        assert record.surface == expression
        assert record.evidence.path == owner + (1, index)
        assert record.evidence.start == 0
        assert record.evidence.end == len(expression)
    return result.references


def _assert_union(root, record, singles, *, level, parent):
    reasons = {single.reason for single in singles if single.status != "resolved"}
    if reasons:
        assert reasons <= set(REASON_PRIORITY)
        reason = next(reason for reason in REASON_PRIORITY if reason in reasons)
        assert record == ref("R2", record.owner, record.surface, record.evidence.path, 0,
                             "unresolved", reason=reason)
    else:
        paths = sorted({target.path for single in singles for target in single.targets})
        assert record == ref("R2", record.owner, record.surface, record.evidence.path, 0,
                             "resolved", targets=tg(*paths))
        assert_resolved_shape(root, record, level=level, parent=parent)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("variant", VARIANTS)
def test_enumeration_is_the_union_of_single_references(mode, variant, record_property):
    root, level, parent, owner = _frame(mode, variant)
    numbers = _present_numbers(root, parent, level)
    generated = list(_enumerations(mode, numbers))
    expressions = [_prefix(mode) + _member(mode, number) for number in numbers]
    expressions.extend(expression for expression, _ in generated)
    records = _records(root, owner, expressions)
    singles = dict(zip(numbers, records[:len(numbers)]))
    for single in singles.values():
        if single.status == "resolved":
            assert_resolved_shape(root, single, level=level, parent=parent)
    for record, (_, members) in zip(records[len(numbers):], generated):
        _assert_union(root, record, [singles[number] for number in members], level=level, parent=parent)
    assert len(generated) == _enumeration_count(numbers)
    record_property("generated_expressions", len(generated))


@pytest.mark.parametrize("mode", MODES)
def test_enumeration_failure_priority_is_independent_of_member_order(mode, record_property):
    root, level, parent, owner = _frame(mode, "mixed-errors")
    numbers = ("1", "2", "3")
    generated = list(_enumerations(mode, numbers))
    expressions = [_prefix(mode) + _member(mode, number) for number in numbers]
    expressions.extend(expression for expression, _ in generated)
    records = _records(root, owner, expressions)
    singles = dict(zip(numbers, records[:len(numbers)]))
    assert tuple(single.reason for single in singles.values()) == (
        "INACTIVE_TARGET", "AMBIGUOUS_TARGET", "NO_TARGET",
    )
    for record, (_, members) in zip(records[len(numbers):], generated):
        _assert_union(root, record, [singles[number] for number in members], level=level, parent=parent)
    assert len(generated) == 180
    record_property("generated_expressions", len(generated))


def _number_key(number):
    return tuple(int(part) for part in number.split("_")) if number is not None else None


def _contiguous(left, right, level):
    if left is None or right is None:
        return False
    if level == "Paragraph":
        return len(left) == len(right) == 1 and right[0] == left[0] + 1
    if len(left) == len(right) == 1:
        return right[0] == left[0] + 1
    if len(left) == 1 and len(right) == 2:
        return right == left + (2,)
    if len(left) == len(right) == 2:
        return left[0] == right[0] and right[1] == left[1] + 1
    return len(left) == 2 and len(right) == 1 and right[0] == left[0] + 1


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("variant", VARIANTS)
def test_contiguous_range_equals_explicit_enumeration(mode, variant, record_property):
    root, level, parent, owner = _frame(mode, variant)
    numbers = [child.get("Num") for child in _at(root, parent) if child.tag == level]
    generated = []
    for first, last in combinations(range(len(numbers)), 2):
        members = numbers[first:last + 1]
        keys = [_number_key(number) for number in members]
        if not all(_contiguous(left, right, level) for left, right in zip(keys, keys[1:])):
            continue
        assert keys[0] < keys[-1]
        range_surface = _prefix(mode) + _member(mode, members[0]) + "から" + _member(mode, members[-1]) + "まで"
        list_surface = _prefix(mode) + "及び".join(_member(mode, number) for number in members)
        generated.append((range_surface, list_surface, members))
    expressions = [surface for range_surface, list_surface, _ in generated
                   for surface in (range_surface, list_surface)]
    records = _records(root, owner, expressions)
    for index, (_, _, members) in enumerate(generated):
        range_record, list_record = records[2 * index:2 * index + 2]
        assert range_record.status == list_record.status
        assert range_record.reason == list_record.reason
        assert range_record.targets == list_record.targets
        assert range_record.citation is list_record.citation is None
        for record in (range_record, list_record):
            if record.status == "resolved":
                assert_resolved_shape(root, record, level=level, parent=parent)
        if variant in {"duplicate-number", "mixed-errors"} and "2" in members:
            assert range_record.status == "unresolved"
            assert range_record.reason == "AMBIGUOUS_TARGET"
    expected_count = 6 if level == "Paragraph" else 10
    if variant in {"missing-number", "mixed-errors"}:
        expected_count = 1 if level == "Paragraph" else 3
    assert len(generated) == expected_count
    record_property("generated_expressions", 2 * len(generated))


LOCALITY_CASES = (
    ("前条第一項及び第三項", "Paragraph", MP + (0,)),
    ("次条第一項から第三項まで", "Paragraph", MP + (2,)),
    ("前条第二項各号", "Item", MP + (0, 2)),
    ("次条第二項各号", "Item", MP + (2, 2)),
    ("前条第二項第二号及び第四号", "Item", MP + (0, 2)),
    ("次条第二項第一号から第三号まで", "Item", MP + (2, 2)),
    ("前条第一号及び第三号", "Item", None),
    ("次条第一号から第三号まで", "Item", None),
    ("前項各号", "Item", MP + (1, 2)),
    ("次項各号", "Item", MP + (1, 4)),
    ("前項第二号", "Item", MP + (1, 2)),
    ("次項第二号の二", "Item", MP + (1, 4)),
    ("前項第一号及び第三号", "Item", MP + (1, 2)),
    ("次項第一号から第三号まで", "Item", MP + (1, 4)),
)


def _locality_frame():
    items = "".join(item(number, "事項。") for number in ITEM_NUMBERS)
    neighbors = [art(number, *(para(p, "規定。", items=items if p == "2" else "")
                               for p in PARAGRAPH_NUMBERS)) for number in ("1", "3")]
    sentences = (
        "前条第一項の規定による。",
        "前条第二項第二号の規定による。",
        "この法律第一条第二項の規定により申請する。",
        "第三条の規定による。",
        "乙法第三条。",
        "同法第三条。",
        "前条ただし書の規定による。",
        "前項の規定による。",
        "この法律において「甲語」とは、乙をいう。",
        "甲（以下この項において「乙語」という。）。",
    )
    middle = art("2", para("1", "規定。"), para("2", "規定。", items=items),
                 para("3", *sentences), para("4", "規定。", items=items))
    preamble = "この法律において、次の各号に掲げる用語の意義は、当該各号に定めるところによる。"
    definitions = art("4", para("1", preamble, items=item("1", "一列だけ。")))
    return law(neighbors[0] + middle + neighbors[1] + definitions), MP + (1, 3)


def test_adding_an_a_to_f_sentence_preserves_all_other_results(record_property):
    baseline_root, owner = _locality_frame()
    baseline = extract(baseline_root)
    assert baseline.definitions
    assert baseline.diagnostics
    assert baseline.references
    for record in baseline.references:
        if record.status == "resolved":
            target = record.targets[0].path
            assert_resolved_shape(baseline_root, record, level=_at(baseline_root, target).tag, parent=target[:-1])
    for surface, level, parent in LOCALITY_CASES:
        root = deepcopy(baseline_root)
        box = _at(root, owner + (1,))
        added_path = owner + (1, len(_children(box)))
        ET.SubElement(box, "Sentence").text = surface + "の規定による。"
        actual = extract(root)
        assert actual.definitions == baseline.definitions, surface
        assert actual.diagnostics == baseline.diagnostics, surface
        assert tuple(record for record in actual.references if record.evidence.path != added_path) == baseline.references, surface
        added = [record for record in actual.references if record.evidence.path == added_path]
        assert len(added) == 1, surface
        (record,) = added
        assert record.rule_id == "R2"
        assert record.owner == owner
        assert record.surface == surface
        assert record.evidence.start == 0
        assert record.evidence.end == len(surface)
        if parent is None:
            assert record == ref("R2", owner, surface, added_path, 0, "unresolved", reason="AMBIGUOUS_TARGET")
        else:
            assert_resolved_shape(root, record, level=level, parent=parent)
        for record in actual.references:
            if record.status == "resolved" and record.evidence.path != added_path:
                target = record.targets[0].path
                assert_resolved_shape(root, record, level=_at(root, target).tag, parent=target[:-1])
    record_property("generated_expressions", len(LOCALITY_CASES))
