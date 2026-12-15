"""Reviewed e-Gov lists and figure references, and their canonical attributes.

The XML parser has already removed comments and processing instructions. Paths
here count all element children from one. No figure reference is dereferenced.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Callable, Iterator, NoReturn
from xml.etree.ElementTree import Element

from .errors import AdapterError


LISTS_ATTR = "@lists-v1"
FIGURES_ATTR = "@figures-v1"
MAX_LIST_GROUPS = 10_000
MAX_LIST_COLUMNS = 10_000
MAX_LIST_SENTENCES = 50_000
MAX_FIGURES = 10_000
MAX_FIGURE_SRC_BYTES = 4096
MAX_ATTRIBUTE_BYTES = 1 << 20
MAX_TOTAL_ATTRIBUTE_BYTES = 4 << 20

_LIST_PATH = ("Law", "LawBody", "SupplProvision", "Article", "Paragraph", "List")
_STYLE_PATH = ("Law", "LawBody", "AppdxStyle", "StyleStruct", "Style")
_LEVELS = ("List", "Sublist1", "Sublist2", "Sublist3")
_LIST_TAG = re.compile(r"ListSentence|SentenceList|Sublist[0-9]*(?:Sentence)?")
_XML_SPACE = " \t\r\n"
_ALLOWED = {
    "Column": {
        "Align": {"left", "center", "right", "justify"},
        "LineBreak": {"true", "false", "0", "1"},
    },
    "Sentence": {
        "Function": {"main", "proviso"},
        "Indent": {"Paragraph", "Item", *(f"Subitem{i}" for i in range(1, 11))},
        "WritingMode": {"vertical", "horizontal"},
    },
    "Line": {"Style": {"dotted", "double", "none", "solid"}},
}
_INLINE = {
    "Sentence": {"Line", "Ruby", "Sup", "Sub"},
    "Line": {"Ruby", "Sup", "Sub"},
    "Ruby": {"Rt"},
}


class _Limit(ValueError):
    """Shared diagnostics for source admission and canonical row decoding."""


@dataclass
class StructureBudget:
    """One instance per law, across every attributes-bearing parent."""

    groups: int = 0
    columns: int = 0
    sentences: int = 0
    figures: int = 0
    total_bytes: int = 0

    def count(self, *, groups: int = 0, columns: int = 0,
              sentences: int = 0, figures: int = 0) -> None:
        self.groups += groups
        self.columns += columns
        self.sentences += sentences
        self.figures += figures
        if self.groups > MAX_LIST_GROUPS:
            raise _Limit("EGOV_XML_LIMIT_LIST_GROUPS")
        if self.columns > MAX_LIST_COLUMNS:
            raise _Limit("EGOV_XML_LIMIT_LIST_COLUMNS")
        if self.sentences > MAX_LIST_SENTENCES:
            raise _Limit("EGOV_XML_LIMIT_LIST_SENTENCES")
        if self.figures > MAX_FIGURES:
            raise _Limit("EGOV_XML_LIMIT_FIGURES")

    def charge(self, size: int, *, previous: int = 0) -> None:
        if previous + size > MAX_ATTRIBUTE_BYTES:
            raise _Limit("EGOV_XML_LIMIT_ATTRIBUTE_BYTES")
        self.total_bytes += size
        if self.total_bytes > MAX_TOTAL_ATTRIBUTE_BYTES:
            raise _Limit("EGOV_XML_LIMIT_TOTAL_ATTRIBUTE_BYTES")


def _valid_src(src: object) -> bool:
    if not isinstance(src, str):
        return False
    if len(src) > MAX_FIGURE_SRC_BYTES or len(src.encode("utf-8")) > MAX_FIGURE_SRC_BYTES:
        raise _Limit("EGOV_XML_LIMIT_FIGURE_SRC_BYTES")
    return bool(src.strip())


def _compact(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class _Attribute:
    """Build a compact JSON array, charging even punctuation as it is added."""

    def __init__(self, budget: StructureBudget) -> None:
        self.budget = budget
        self.data = bytearray()
        self.open_array()

    def _write(self, part: bytes) -> None:
        if self.data and not self.data.endswith(b"[") and part != b"]":
            part = b"," + part
        self.budget.charge(len(part), previous=len(self.data))
        self.data.extend(part)

    def open_array(self) -> None:
        self._write(b"[")

    def close_array(self) -> None:
        self._write(b"]")

    def item(self, value: object) -> None:
        self._write(_compact(value).encode("utf-8"))

    def finish(self) -> str:
        self.close_array()
        return self.data.decode("utf-8")


def _unsupported(element: Element) -> NoReturn:
    tag = element.tag.rsplit("}", 1)[-1]
    raise AdapterError(f"EGOV_XML_UNSUPPORTED_STRUCTURE:{tag}")


def _check_attributes(element: Element) -> None:
    allowed = _ALLOWED.get(element.tag, {})
    for key, value in element.attrib.items():
        if key == "Num" and element.tag in {"Column", "Sentence"}:
            # Check the lexical form without converting an unbounded integer.
            if not re.fullmatch(r"\+?[0-9]+", value) or not value.lstrip("+0"):
                _unsupported(element)
        elif key not in allowed or value not in allowed[key]:
            _unsupported(element)


def _sequence(element: Element, *parts: tuple[str, str]) -> Iterator[tuple[int, Element]]:
    """Match a complete element-only sequence, yielding one-based positions."""
    if (element.text or "").strip(_XML_SPACE):
        _unsupported(element)
    index = 0
    for tag, repeat in parts:
        start = index
        while index < len(element) and element[index].tag == tag:
            child = element[index]
            index += 1
            if any("}" in key for key in child.attrib):
                _unsupported(child)
            if (child.tail or "").strip(_XML_SPACE):
                _unsupported(element)
            yield index, child
            if repeat in {"", "?"}:
                break
        if index == start and repeat in {"", "+"}:
            _unsupported(element[index] if index < len(element) else element)
    if index != len(element):
        _unsupported(element[index])


def _sentence_length(element: Element) -> int:
    """All mixed character data counts, including inline readings and tails."""
    _check_attributes(element)
    size = len(element.text or "")
    for child in element:
        if child.tag not in _INLINE.get(element.tag, ()):
            _unsupported(child)
        size += _sentence_length(child) + len(child.tail or "")
    return size


def _sentences(container: Element, offset: int, result: _Attribute) -> int:
    result.open_array()
    for _, sentence in _sequence(container, ("Sentence", "+")):
        result.budget.count(sentences=1)
        end = offset + _sentence_length(sentence)
        result.item([offset, end])
        offset = end
    result.close_array()
    return offset


def _group(group: Element, path: tuple[int, ...], offset: int, result: _Attribute) -> int:
    result.budget.count(groups=1)
    _check_attributes(group)
    parts = [(group.tag + "Sentence", "")]
    if len(path) < len(_LEVELS):
        parts.append((_LEVELS[len(path)], "*"))
    for index, child in _sequence(group, *parts):
        if index != 1:
            offset = _group(child, (*path, index), offset, result)
            continue
        _check_attributes(child)
        if not len(child):
            _unsupported(child)
        mode = child[0].tag
        if mode not in {"Sentence", "Column"}:
            _unsupported(child[0])
        result.open_array()
        result.item(path)
        result.item(mode)
        result.open_array()
        if mode == "Sentence":
            offset = _sentences(child, offset, result)
        else:
            for _, column in _sequence(child, ("Column", "+")):
                result.budget.count(columns=1)
                _check_attributes(column)
                offset = _sentences(column, offset, result)
        result.close_array()
        result.close_array()
    return offset


def _lists(paragraph: Element, budget: StructureBudget, text_length: Callable[[Element], int]) -> str:
    result = _Attribute(budget)
    offset = 0
    for index, child in _sequence(
        paragraph, ("ParagraphCaption", "?"), ("ParagraphNum", ""),
        ("ParagraphSentence", ""), ("Item", "+"), ("List", "+"),
    ):
        if child.tag == "List":
            offset = _group(child, (index,), offset, result)
        else:
            offset += text_length(child)
    return result.finish()


def _figures(appendix: Element, budget: StructureBudget) -> str:
    result = _Attribute(budget)
    for i, struct in _sequence(
        appendix, ("AppdxStyleTitle", "?"), ("RelatedArticleNum", "?"),
        ("StyleStruct", "*"), ("Remarks", "?"),
    ):
        if struct.tag != "StyleStruct":
            continue
        _check_attributes(struct)
        for j, style in _sequence(
            struct, ("StyleStructTitle", "?"), ("Remarks", "*"), ("Style", ""), ("Remarks", "*"),
        ):
            if style.tag == "StyleStructTitle":
                _check_attributes(style)
                if len(style):
                    _unsupported(style)
            if style.tag != "Style" or not len(style):
                continue
            _check_attributes(style)
            offset = len(style.text or "")
            for k, figure in enumerate(style, 1):
                if figure.tag != "Fig" or len(figure) or figure.text or set(figure.attrib) != {"src"}:
                    _unsupported(figure)
                budget.count(figures=1)
                src = figure.attrib["src"]
                if not _valid_src(src):
                    _unsupported(figure)
                result.item([[i, j, k], offset, src])
                offset += len(figure.tail or "")
    return result.finish()


def collect_structure(
    root: Element, known_tags: set[str], fail_closed_tags: set[str],
    text_length: Callable[[Element], int],
) -> dict[Element, tuple[str, str]]:
    """Check the complete tree and collect each extended parent's attribute once."""
    attributes: dict[Element, tuple[str, str]] = {}
    budget = StructureBudget()
    trail: list[Element] = []

    def visit(element: Element, namespace_error: Element | None) -> None:
        tag = element.tag.rsplit("}", 1)[-1]
        if namespace_error is None and (tag != element.tag or any("}" in k for k in element.attrib)):
            namespace_error = element
        if tag == "Fig" and trail and trail[-1].tag.rsplit("}", 1)[-1] in {"AppdxStyle", "StyleStruct"}:
            _unsupported(element)
        if tag == "List" or (tag == "Style" and len(element)):
            expected = _LIST_PATH if tag == "List" else _STYLE_PATH
            if namespace_error is not None:
                _unsupported(namespace_error)
            if tuple(item.tag for item in trail) != expected[:-1]:
                _unsupported(element)
            owner = trail[-1] if tag == "List" else trail[-2]
            if owner not in attributes:
                if tag == "List":
                    attributes[owner] = (LISTS_ATTR, _lists(owner, budget, text_length))
                else:
                    attributes[owner] = (FIGURES_ATTR, _figures(owner, budget))
            # The closed grammar checked every descendant, including empty leaves.
            return
        if tag in fail_closed_tags or _LIST_TAG.fullmatch(tag) or (tag not in known_tags and len(element)):
            _unsupported(element)
        trail.append(element)
        for child in element:
            visit(child, namespace_error)
        trail.pop()

    try:
        visit(root, None)
    except _Limit as exc:
        raise AdapterError(str(exc)) from exc
    return attributes


def _require(condition: bool, key: str) -> None:
    if not condition:
        raise ValueError(f"NODE_ATTRIBUTES:{key}")


def _list_records(records: list, text_length: int, budget: StructureBudget) -> None:
    previous: list[int] = []
    offset = None
    for record in records:
        budget.count(groups=1)
        _require(type(record) is list and len(record) == 3, LISTS_ATTR)
        path, mode, columns = record
        _require(type(path) is list and 1 <= len(path) <= len(_LEVELS)
                 and all(type(n) is int for n in path), LISTS_ATTR)
        # In preorder the next record is either a first child or the next
        # sibling of the previous record or one of its ancestors.
        if not previous:
            _require(len(path) == 1 and path[0] >= 4, LISTS_ATTR)
        elif len(path) > len(previous):
            _require(path == [*previous, 2], LISTS_ATTR)
        else:
            depth = len(path) - 1
            _require(path[:-1] == previous[:depth] and path[-1] == previous[depth] + 1, LISTS_ATTR)
        previous = path
        _require(type(columns) is list and bool(columns), LISTS_ATTR)
        if mode == "Column":
            budget.count(columns=len(columns))
        else:
            _require(mode == "Sentence" and len(columns) == 1, LISTS_ATTR)
        for column in columns:
            _require(type(column) is list and bool(column), LISTS_ATTR)
            budget.count(sentences=len(column))
            for span in column:
                _require(type(span) is list and len(span) == 2, LISTS_ATTR)
                start, end = span
                _require(type(start) is int and type(end) is int and 0 <= start <= end <= text_length
                         and (offset is None or start == offset), LISTS_ATTR)
                offset = end
    _require(offset == text_length, LISTS_ATTR)


def _figure_records(records: list, text_length: int, budget: StructureBudget) -> None:
    budget.count(figures=len(records))
    previous: list[int] = []
    earlier = last = 0
    for record in records:
        _require(type(record) is list and len(record) == 3, FIGURES_ATTR)
        path, offset, src = record
        _require(type(path) is list and len(path) == 3
                 and all(type(n) is int and n > 0 for n in path), FIGURES_ATTR)
        if not previous or path[0] > previous[0]:
            # A StyleStruct has exactly one Style. Other structs may have
            # only text and so need not appear in the recorded paths.
            _require(path[2] == 1, FIGURES_ATTR)
            earlier += last
            last = 0
        else:
            _require(path[:2] == previous[:2] and path[2] == previous[2] + 1, FIGURES_ATTR)
        _require(type(offset) is int and last <= offset <= text_length - earlier, FIGURES_ATTR)
        _require(_valid_src(src), FIGURES_ATTR)
        previous, last = path, offset


def validate_attributes(
    kind: str, attributes: dict[str, str], text_length: int, budget: StructureBudget,
) -> None:
    """Check e-Gov row syntax. Only replay can establish agreement with XML."""
    for key, owner, tag, validate in (
        (LISTS_ATTR, "paragraph", "Paragraph", _list_records),
        (FIGURES_ATTR, "appendix", "AppdxStyle", _figure_records),
    ):
        if key not in attributes:
            continue
        _require(kind == owner and attributes.get("egov_tag") == tag, key)
        value = attributes[key]
        # Bound the UTF-8 allocation and charge the law before parsing any
        # embedded JSON. The enclosing row was already decoded by its reader.
        if len(value) > MAX_ATTRIBUTE_BYTES:
            raise _Limit("EGOV_XML_LIMIT_ATTRIBUTE_BYTES")
        try:
            budget.charge(len(value.encode("utf-8")))
            records = json.loads(value)
        except _Limit:
            raise
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"NODE_ATTRIBUTES:{key}") from exc
        _require(type(records) is list and bool(records), key)
        validate(records, text_length, budget)
        _require(_compact(records) == value, key)
