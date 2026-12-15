"""Rule-based extraction of defined terms and provision references (stage 1).

This module reads one e-Gov ``Law`` element and returns definitions,
references and structural diagnostics positioned by XML child-index paths.
It is a pure function of the element: it performs no I/O, reads no
environment, does not mutate its input, and returns equal values for equal
input.  Binding the results to canonical nodes and writing
``derived/relations.json`` are separate, later steps.

The rules are the stage-1 subset of the J-LEGAL-OKF relations plan:

* definitions ``D1`` (items under a fixed definition preamble), ``D2``
  (one quoted term in a fixed sentence), ``D3`` (parenthetical aliases),
  ``D4`` (subitem definitions) and ``D5`` (scoped quoted definitions), with
  diagnostics ``COLUMN_SHAPE``, ``MIXED_TERM`` and ``EMPTY_TERM`` for ``D1``;
* references ``R1`` (explicit self-law), ``R2`` (previous/next provisions,
  lists, counted/all-previous siblings and paragraph passages), ``R3``
  (law name omitted; recorded as
  ``SCOPE_UNCERTAIN`` only), ``X1``/``X2`` (another law named by a plain
  title: single, two-article list, range), ``U1`` (context needed) and
  ``U2`` (recognised but unsupported).

Paths count element children only, from ``Law``, starting at 0.  Comments
and processing instructions (children whose ``tag`` is not a string) are
neither counted nor walked; their ``tail`` text still belongs to the parent's
text.  Character offsets are Python ``str`` indices (Unicode code points) into
a simple ``Sentence``'s character data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator
from xml.etree.ElementTree import Element

from .egov import _NODE_TAGS, _attribute, _local

Path = tuple[int, ...]


@dataclass(frozen=True)
class MainArticle:
    """A main-provision article's path, parsed number key and activity status."""

    path: Path
    key: tuple[int, tuple[int, ...]] | None
    inactive: bool


@dataclass(frozen=True)
class Evidence:
    path: Path
    start: int | None
    end: int | None


@dataclass(frozen=True)
class Target:
    path: Path
    passages: tuple[Path, ...] = ()


@dataclass(frozen=True)
class Citation:
    law_title: str
    title_start: int
    title_end: int
    article: int
    branch: tuple[int, ...]
    end_article: int | None = None
    end_branch: tuple[int, ...] | None = None


@dataclass(frozen=True)
class Scope:
    kind: str
    path: Path | None = None
    surface: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Definition:
    rule_id: str
    owner: Path
    term: str
    evidence: Evidence
    scope: Scope


@dataclass(frozen=True)
class Reference:
    rule_id: str
    owner: Path
    surface: str
    evidence: Evidence
    status: str
    targets: tuple[Target, ...] | None = None
    reason: str | None = None
    citation: Citation | None = None


@dataclass(frozen=True)
class Diagnostic:
    rule_id: str
    owner: Path
    reason: str
    evidence: Evidence


@dataclass(frozen=True)
class Extraction:
    definitions: tuple[Definition, ...] = ()
    references: tuple[Reference, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


# ---- vocabulary ---------------------------------------------------------------

# Whitespace for every "blank"/"trim" decision in this module (plan rule 13).
WS = " \t\r\n　"
_WS_CLASS = "[ \t\r\n　]"

SELF_NAMES = {
    "Act": "この法律",
    "CabinetOrder": "この政令",
    "MinisterialOrdinance": "この省令",
    "Rule": "この規則",
}
# Recognised in references only; never admitted for definitions.
_UNSUPPORTED_SELF_NAMES = ("この府令", "この命令")
_ALL_SELF_NAMES = tuple(SELF_NAMES.values()) + _UNSUPPORTED_SELF_NAMES

_SCOPE_TAGS = {
    "この編": "Part",
    "この章": "Chapter",
    "この節": "Section",
    "この款": "Subsection",
    "この目": "Division",
    "この条": "Article",
    "この項": "Paragraph",
    "この号": "Item",
}
_SUBITEM_TAGS = {f"Subitem{level}" for level in range(1, 11)}
_DEFINITION_SENTENCE_TAGS = {"ParagraphSentence", "ItemSentence"} | {
    f"{tag}Sentence" for tag in _SUBITEM_TAGS
}

_BRACKETS = {"「": "」", "『": "』", "（": "）", "(": ")", "【": "】", "［": "］", "[": "]"}
_CLOSERS = set(_BRACKETS.values())
_MASK = "\x00"

# Elements whose subtree is never a source of candidates.
_EXCLUDED_CONTAINERS = {"TableStruct", "QuoteStruct", "AmendProvision", "NewProvision", "SupplProvision"}
# Containers through which a main-provision article may be nested.
_ARTICLE_CONTAINERS = {"MainProvision", "Part", "Chapter", "Section", "Subsection", "Division"}

_NUM_ATTRIBUTE = re.compile(r"[1-9][0-9]*(?:_[1-9][0-9]*)*")

# N: 1..9999 as ASCII digits, full-width digits (no leading zero, no mixing) or
# ordinary kanji numerals (no 〇, no 一 before 十/百/千).
_KD = "一二三四五六七八九"
_KD2 = "二三四五六七八九"
_N = (
    "(?:[1-9][0-9]{0,3}"
    "|[１-９][０-９]{0,3}"
    f"|(?=[{_KD}十百千])(?:[{_KD2}]?千)?(?:[{_KD2}]?百)?(?:[{_KD2}]?十)?[{_KD}]?)"
)
_A = f"第{_N}条(?:の{_N})*"
_P = f"第{_N}項"
_I = f"第{_N}号(?:の{_N})*"
_T = f"{_A}(?:{_P}(?:{_I})?)?"

_KANJI = "㐀-䶿一-鿿\U00020000-\U0003ffff々"
_LAW_NAME = f"(?:[{_KANJI}]|に関する)+?(?:法律|法)"
_EXCLUDED_LAW_NAMES = {"同法", "本法", "各法", "両法"}
_EXCLUDED_LAW_PREFIXES = ("旧", "前記", "当該", "改正前", "改正後")

_PROVISION_CLAUSE = "の規定により"
_CONNECTORS = ("若しくは", "並びに", "及び", "又は", "、")
_ADJACENT_U2 = ("若しくは", "並びに", "ただし書", "及び", "又は", "から", "まで", "各号")
_REL_START_CHARS = set("はがをにともでてば")
_REL_END_CHARS = set("のにをがはへでとも")
_PASSAGES = ("各号列記以外の部分", "ただし書", "本文", "前段", "後段")


def _num(text: str) -> int:
    """Value of a string already matched by ``_N``."""
    if text[0] in "0123456789":
        return int(text)
    if text[0] in "０１２３４５６７８９":
        return int(text.translate(str.maketrans("０１２３４５６７８９", "0123456789")))
    total = digit = 0
    for char in text:
        if char in _KD:
            digit = _KD.index(char) + 1
        else:
            total += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[char]
            digit = 0
    return total + digit


def _article_key(text: str) -> tuple[int, tuple[int, ...]]:
    """(main, branches) of an ``_A`` (or ``_I``) match such as 第三条の二."""
    numbers = re.findall(_N, text.replace("第", "").replace("条", "").replace("号", ""))
    values = tuple(_num(value) for value in numbers if value)
    return values[0], values[1:]


# ---- tree helpers ---------------------------------------------------------------


def _children(element: Element) -> list[Element]:
    return [child for child in element if isinstance(child.tag, str)]


def _name(element: Element) -> str:
    return _local(element.tag)


def _flag(element: Element) -> bool:
    return any((_attribute(element, name) or "").strip().lower() == "true" for name in ("Delete", "Hide"))


def _num_key(element: Element) -> tuple[int, tuple[int, ...]] | None:
    value = _attribute(element, "Num")
    if value is None or not _NUM_ATTRIBUTE.fullmatch(value):
        return None
    parts = tuple(_big_int(part) for part in value.split("_"))
    return parts[0], parts[1:]


def _big_int(digits: str) -> int:
    """int() of an ASCII digit string of any length (avoids the str->int digit limit)."""
    value = 0
    for index in range(0, len(digits), 1000):
        chunk = digits[index:index + 1000]
        value = value * 10 ** len(chunk) + int(chunk)
    return value


def _contiguous(prev: tuple[int, tuple[int, ...]] | None, cur: tuple[int, tuple[int, ...]] | None) -> bool:
    if prev is None or cur is None:
        return False
    (pm, pb), (cm, cb) = prev, cur
    if len(pb) > 1 or len(cb) > 1:
        return False
    if not pb and not cb:
        return cm == pm + 1
    if not pb and cb:
        return cm == pm and cb == (2,)
    if pb and cb:
        return cm == pm and cb[0] == pb[0] + 1
    return cm == pm + 1  # one-level branch to the next main article


class _Tree:
    def __init__(self, law: Element) -> None:
        self.law = law
        self.parent: dict[int, Element | None] = {id(law): None}
        self.path: dict[int, Path] = {id(law): ()}
        self.order: dict[int, int] = {id(law): 0}
        self._walk(law, ())

    def _walk(self, element: Element, path: Path) -> None:
        for index, child in enumerate(_children(element)):
            self.parent[id(child)] = element
            self.path[id(child)] = path + (index,)
            self.order[id(child)] = len(self.order)
            self._walk(child, path + (index,))

    def ancestors(self, element: Element) -> Iterator[Element]:
        current = self.parent.get(id(element))
        while current is not None:
            yield current
            current = self.parent.get(id(current))

    def inactive(self, element: Element) -> bool:
        return _flag(element) or any(_flag(item) for item in self.ancestors(element))

    def nearest(self, element: Element, names: set[str] | str) -> Element | None:
        wanted = {names} if isinstance(names, str) else names
        return next((item for item in self.ancestors(element) if _name(item) in wanted), None)


def _simple_text(sentence: Element) -> str | None:
    """Character data of a Sentence with no element children, else None."""
    if _children(sentence):
        return None
    parts = [sentence.text or ""]
    parts.extend(child.tail or "" for child in sentence)  # comments / PIs only
    return "".join(parts)


def _active_text(element: Element) -> str:
    """Descendant character data, skipping Delete/Hide subtrees (plan rule 9)."""
    if _flag(element):
        return ""
    parts = [element.text or ""]
    for child in element:
        if isinstance(child.tag, str):
            parts.append(_active_text(child))
        parts.append(child.tail or "")
    return "".join(parts)


def _first_child(element: Element, name: str) -> Element | None:
    return next((child for child in _children(element) if _name(child) == name), None)


def law_title(law: Element) -> str | None:
    """Return the stripped active LawTitle, or None if absent or empty."""
    body = _first_child(law, "LawBody")
    title_element = _first_child(body, "LawTitle") if body is not None else None
    if title_element is None:
        title_element = _first_child(law, "LawTitle")
    title = _active_text(title_element).strip(WS) if title_element is not None else ""
    return title or None


def _main_provision(law: Element) -> Element | None:
    body = _first_child(law, "LawBody")
    return _first_child(body, "MainProvision") if body is not None else None


def _main_article_elements(container: Element) -> Iterator[Element]:
    for child in _children(container):
        name = _name(child)
        if name == "Article":
            yield child
        elif name in _ARTICLE_CONTAINERS:
            yield from _main_article_elements(child)


def main_articles(law: Element) -> list[MainArticle]:
    """Describe main-provision articles in document order, including inactive ones."""
    main = _main_provision(law)
    if main is None:
        return []
    tree = _Tree(law)
    return [
        MainArticle(tree.path[id(article)], _num_key(article), tree.inactive(article))
        for article in _main_article_elements(main)
    ]


# ---- bracket masking and tokens -------------------------------------------------


def _mask_brackets(text: str) -> str | None:
    """Replace bracket pairs and their contents with _MASK; None if unbalanced."""
    out = list(text)
    stack: list[tuple[str, int]] = []
    for index, char in enumerate(text):
        if char in _BRACKETS:
            stack.append((_BRACKETS[char], index))
        elif char in _CLOSERS:
            if not stack or stack[-1][0] != char:
                return None
            _, start = stack.pop()
            if not stack:
                for position in range(start, index + 1):
                    out[position] = _MASK
    if stack:
        return None
    return "".join(out)


def _bracket_pairs(text: str) -> dict[int, int]:
    """Opening-to-closing offsets in text already checked by _mask_brackets."""
    pairs: dict[int, int] = {}
    stack: list[int] = []
    for index, char in enumerate(text):
        if char in _BRACKETS:
            stack.append(index)
        elif char in _CLOSERS:
            pairs[stack.pop()] = index
    return pairs


_SELF_ALT = "|".join(_ALL_SELF_NAMES)
_TOKEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("self", re.compile(f"(?:{_SELF_ALT})の?{_T}")),
    ("same_law", re.compile(f"同法{_T}")),
    ("u2", re.compile(f"附則{_A}(?:{_P})?(?:{_I})?|別表第{_N}|同条(?:{_P})?(?:{_I})?|同項(?:{_I})?|同号|前各条|次{_N}条|各号")),
    ("rel", re.compile(f"(?:前各[条項号]|前{_N}[条項号]|[前次][条項号])(?:{_P}|{_I}|の?各[項号])*")),
    ("t", re.compile(_T)),
)


@dataclass(frozen=True)
class _Token:
    kind: str
    start: int
    end: int


def _tokens(work: str, start: int, end: int) -> list[_Token]:
    """Longest-match reference word forms in work[start:end], left to right."""
    found: list[_Token] = []
    position = start
    while position < end:
        best: _Token | None = None
        for kind, pattern in _TOKEN_PATTERNS:
            match = pattern.match(work, position, end)
            if match and match.end() > position and (best is None or match.end() > best.end):
                best = _Token(kind, position, match.end())
        if best is None:
            position += 1
            continue
        found.append(best)
        position = best.end
    return found


# ---- relative references (R2) -------------------------------------------------


@dataclass(frozen=True)
class _RelPart:
    low: tuple[int, tuple[int, ...]]
    high: tuple[int, tuple[int, ...]] | None = None


@dataclass
class _Rel:
    start: int
    end: int
    origin: str          # Basic, counted/each-previous or same-paragraph origin; "" if unsupported.
    supported: bool
    paragraph: int | None = None
    selection: tuple[_RelPart, ...] = ()
    selection_level: str | None = None
    all_paragraphs: bool = False
    all_items: bool = False
    chain: bool = False
    count: int | None = None
    all_previous: bool = False
    passage: str | None = None


_ORIGIN = re.compile(f"前各[条項号]|前{_N}[条項号]|次{_N}条|[前次][条項号]")
_P_RE = re.compile(_P)
_I_RE = re.compile(_I)
_SINGLE_PASSAGE_RE = re.compile("の?(本文|ただし書|各号列記以外の部分)")
_REL_FOLLOWUP_RE = re.compile(
    f"(?:の?(?:{_P}|{_I}|各項|各号|{'|'.join(_PASSAGES)})"
    f"|(?:{'|'.join(_CONNECTORS)})(?:{_P}|{_I}|{'|'.join(_PASSAGES)}))"
)


def _same_level_list(work: str, position: int, level: re.Pattern[str]) -> tuple[int, int]:
    """Consume ``level (sep level | から level まで)*``; return (end, extra elements)."""
    match = level.match(work, position)
    if not match:
        return position, -1
    end, extra = match.end(), 0
    while True:
        moved = False
        for sep in _CONNECTORS:
            if work.startswith(sep, end):
                nxt = level.match(work, end + len(sep))
                if nxt:
                    end, extra, moved = nxt.end(), extra + 1, True
                    break
        if not moved and work.startswith("から", end):
            nxt = level.match(work, end + 2)
            if nxt and work.startswith("まで", nxt.end()):
                end, extra, moved = nxt.end() + 2, extra + 1, True
        if not moved:
            return end, extra


def _rel_parts(work: str, start: int, end: int, level: re.Pattern[str]) -> tuple[_RelPart, ...] | None:
    """Interpret an already consumed list, rejecting reversed or overlapping parts."""
    def key(match: re.Match[str]) -> tuple[int, tuple[int, ...]]:
        if level is _P_RE:
            return _num(match.group()[1:-1]), ()
        return _article_key(match.group())

    parts: list[_RelPart] = []
    position = start
    while position < end:
        match = level.match(work, position, end)
        if match is None:
            return None
        low, high, position = key(match), None, match.end()
        if work.startswith("から", position):
            match = level.match(work, position + 2, end)
            if match is None or not work.startswith("まで", match.end()):
                return None
            high, position = key(match), match.end() + 2
            if low >= high:
                return None
        parts.append(_RelPart(low, high))
        if position == end:
            break
        separator = next((sep for sep in _CONNECTORS if work.startswith(sep, position)), None)
        if separator is None:
            return None
        position += len(separator)
    ordered = sorted(parts, key=lambda part: part.low)
    if any((left.high or left.low) >= right.low for left, right in zip(ordered, ordered[1:])):
        return None
    return tuple(parts)


def _parse_rel(work: str, start: int) -> _Rel | None:
    origin = _ORIGIN.match(work, start)
    if not origin:
        return None
    text = origin.group(0)
    supported_origin = text in {"前条", "次条", "前項", "次項", "前号", "次号"}
    rel = _Rel(start, origin.end(), text if supported_origin else "", supported_origin)
    position = origin.end()

    # A passage names one paragraph. Match it here, before 各号 can consume
    # the beginning of 各号列記以外の部分; lists and item suffixes do not qualify.
    if text in {"前条", "次条", "前項", "次項"}:
        paragraph = _P_RE.match(work, position) if text in {"前条", "次条"} else None
        passage = _SINGLE_PASSAGE_RE.match(work, paragraph.end() if paragraph else position)
        if passage:
            rel.paragraph = _num(paragraph.group()[1:-1]) if paragraph else None
            rel.passage, rel.end = passage.group(1), passage.end()
            return rel

    def selection(level: re.Pattern[str]) -> None:
        nonlocal position
        end, _ = _same_level_list(work, position, level)
        parts = _rel_parts(work, position, end, level)
        rel.selection = parts or ()
        rel.selection_level = "Paragraph" if level is _P_RE else "Item"
        if parts is None:
            rel.supported = False
        position = end

    if text in {"前条", "次条"}:
        each = re.compile("の?各項").match(work, position)
        if each:
            rel.all_paragraphs, position = True, each.end()
            if re.compile("の?各号").match(work, position):
                rel.supported = False  # 前条各項各号: several levels at once
                position = re.compile("の?各号").match(work, position).end()
        elif _P_RE.match(work, position):
            first = _P_RE.match(work, position)
            rel.paragraph = _num(re.fullmatch(f"第({_N})項", first.group(0)).group(1))
            selection(_P_RE)
            single_paragraph = len(rel.selection) == 1 and rel.selection[0].high is None
            each_item = re.compile("の?各号").match(work, position)
            if each_item:
                rel.all_items, position = True, each_item.end()
                rel.selection, rel.selection_level = (), "Item"
                rel.supported = rel.supported and single_paragraph
            elif _I_RE.match(work, position):
                selection(_I_RE)
                rel.supported = rel.supported and single_paragraph
        else:
            each_item = re.compile("の?各号").match(work, position)
            if each_item:
                rel.all_items, position = True, each_item.end()
            elif _I_RE.match(work, position):
                selection(_I_RE)
    elif text in {"前項", "次項"}:
        each_item = re.compile("の?各号").match(work, position)
        if each_item:
            rel.all_items, position = True, each_item.end()
        elif _I_RE.match(work, position):
            selection(_I_RE)
    else:
        # 前N条/前各項 etc. may still carry numbers; consume them so they are not re-scanned.
        while True:
            nxt = _P_RE.match(work, position) or _I_RE.match(work, position) or re.compile("の?各[項号]").match(work, position)
            if not nxt:
                break
            position = nxt.end()
    multiple = len(rel.selection) > 1 or any(part.high is not None for part in rel.selection)
    if ((multiple or text in {"前項", "次項"}) and rel.selection
            and re.compile("の?各号").match(work, position)):
        rel.supported = False
    if (multiple and rel.selection_level == "Paragraph"
            and re.compile("の?" + _I).match(work, position)):
        rel.supported = False
    passage = re.compile("の?(?:" + "|".join(_PASSAGES) + ")").match(work, position)
    if passage:
        rel.supported, position = False, passage.end()
    if position == origin.end():
        counted = re.fullmatch(f"前({_N})([条項号])", text)
        if counted and _num(counted.group(1)) >= 2:
            rel.origin, rel.supported = text, True
            rel.count = _num(counted.group(1))
        elif text in {"前各項", "前各号"}:
            rel.origin, rel.supported, rel.all_previous = text, True, True
    rel.end = position
    return rel


def _rel_startable(work: str, position: int) -> bool:
    back = position - 1
    while back >= 0 and work[back] in WS:
        back -= 1
    return back < 0 or work[back] in "、。" or work[back] in _REL_START_CHARS


def _rel_terminal_ok(work: str, end: int) -> bool:
    return end >= len(work) or work[end] in "、。" + _MASK or work[end] in _REL_END_CHARS


# ---- extraction ---------------------------------------------------------------


class _Extractor:
    def __init__(self, law: Element) -> None:
        self.tree = _Tree(law)
        self.law = law
        self.law_type = _attribute(law, "LawType") or ""
        self.self_name = SELF_NAMES.get(self.law_type)
        self.title = law_title(law)
        self.main = _main_provision(law)
        self.articles = list(_main_article_elements(self.main)) if self.main is not None else []
        self.definitions: list[Definition] = []
        self.references: list[Reference] = []
        self.diagnostics: list[Diagnostic] = []

    # -- structure --------------------------------------------------------------

    def _in_scope(self, element: Element) -> bool:
        if self.main is None or self.tree.inactive(element):
            return False
        names = [_name(item) for item in self.tree.ancestors(element)]
        return "MainProvision" in names and not any(name in _EXCLUDED_CONTAINERS for name in names)

    def _owner(self, element: Element) -> Element:
        found = self.tree.nearest(element, set(_NODE_TAGS))
        return self.law if found is None else found

    def _p(self, element: Element) -> Path:
        return self.tree.path[id(element)]

    # -- definitions --------------------------------------------------------------

    def definitions_pass(self) -> None:
        if self.main is None:
            return
        bad = "".join(re.escape(char) for char in list(_BRACKETS) + list(_CLOSERS))
        d1 = d2 = None
        if self.self_name is not None:
            name = re.escape(self.self_name)
            d1 = re.compile(f"{name}において、?次の各号に掲げる用語の意義は、?(?:それぞれ)?当該各号に定めるところによる。")
            d2 = re.compile(f"{name}において、?「([^{bad}]+)」とは、?([^{bad}]+)をいう。")
        d3 = re.compile(f"以下(?:([^{bad}]+)において)?(?:単に)?「([^{bad}]+)」という。）")
        d4 = re.compile(f".+をいう。(以下(?:([^{bad}]+)において)?同じ。)?", re.DOTALL)
        d5 = re.compile(f"([^{bad}]+)において、?「([^{bad}]+)」とは、?(.+)をいう。", re.DOTALL)
        for paragraph in self.main.iter():
            if not isinstance(paragraph.tag, str) or _name(paragraph) != "Paragraph" or not self._in_scope_node(paragraph):
                continue
            sentence_box = next((child for child in _children(paragraph) if _name(child) == "ParagraphSentence"), None)
            if sentence_box is None:
                continue
            sentences = _children(sentence_box)
            if len(sentences) == 1 and _name(sentences[0]) == "Sentence":
                text = _simple_text(sentences[0])
                if text is not None and d1 is not None and d1.fullmatch(text):
                    self._d1_items(paragraph)
            for sentence in sentences:
                if _name(sentence) != "Sentence":
                    continue
                text = _simple_text(sentence)
                match = d2.fullmatch(text) if text is not None and d2 is not None else None
                if match and match.group(1).strip(WS) and match.group(2).strip(WS):
                    self.definitions.append(Definition("D2", self._p(paragraph), match.group(1), Evidence(self._p(sentence), match.start(1), match.end(1)), Scope("law")))
                elif match is None and text is not None and self._in_scope(sentence):
                    self._d5_sentence(paragraph, sentence, text, d5)
        for box in self.main.iter():
            if not isinstance(box.tag, str) or _name(box) not in _DEFINITION_SENTENCE_TAGS:
                continue
            sentences = _children(box)
            for sentence in sentences:
                if _name(sentence) != "Sentence" or not self._in_scope(sentence):
                    continue
                text = _simple_text(sentence)
                if text is None or _mask_brackets(text) is None:
                    continue
                pairs = _bracket_pairs(text)
                self._d3_sentence(sentence, text, pairs, d3)
                subitem = self.tree.parent[id(box)]
                if (
                    len(sentences) == 1
                    and subitem is not None
                    and _name(subitem) in _SUBITEM_TAGS
                    and _name(box) == f"{_name(subitem)}Sentence"
                ):
                    self._d4_sentence(subitem, sentence, text, pairs, d4)

    def _definition_scope(self, surface: str | None, sentence: Element) -> Scope | None:
        if surface is None or surface == self.self_name:
            return Scope("law")
        if not surface or surface in _ALL_SELF_NAMES or any(char in _BRACKETS or char in _CLOSERS for char in surface):
            return None
        tag = _SCOPE_TAGS.get(surface)
        if tag is None:
            return Scope("unresolved", surface=surface, reason="SCOPE_UNSUPPORTED")
        ancestor = self.tree.nearest(sentence, tag)
        if ancestor is None:
            return Scope("unresolved", surface=surface, reason="SCOPE_UNAVAILABLE")
        return Scope("node", path=self._p(ancestor))

    def _d3_sentence(self, sentence: Element, text: str, pairs: dict[int, int], pattern: re.Pattern[str]) -> None:
        for match in pattern.finditer(text):
            if match.start() == 0 or text[match.start() - 1] not in "（。、":
                continue
            opened = [start for start, end in pairs.items() if start < match.start() < end]
            if not opened:
                continue
            innermost = max(opened)
            if text[innermost] != "（" or pairs[innermost] != match.end() - 1 or not match.group(2).strip(WS):
                continue
            scope = self._definition_scope(match.group(1), sentence)
            if scope is not None:
                self.definitions.append(Definition("D3", self._p(self._owner(sentence)), match.group(2), Evidence(self._p(sentence), match.start(2), match.end(2)), scope))

    def _d4_sentence(self, subitem: Element, sentence: Element, text: str, pairs: dict[int, int], pattern: re.Pattern[str]) -> None:
        opening = text.find("（")
        term = text[:opening] if opening >= 0 else ""
        if not term.strip(WS) or any(char in _BRACKETS or char in _CLOSERS for char in term) or pairs.get(opening) != len(text) - 1:
            return
        body = text[opening + 1:-1]
        match = pattern.fullmatch(body)
        if match is None or _mask_brackets(body) is None:
            return
        scope = (
            Scope("node", path=self._p(subitem))
            if match.group(1) is None
            else self._definition_scope(match.group(2), sentence)
        )
        if scope is not None:
            self.definitions.append(Definition("D4", self._p(subitem), term, Evidence(self._p(sentence), 0, opening), scope))

    def _d5_sentence(self, paragraph: Element, sentence: Element, text: str, pattern: re.Pattern[str]) -> None:
        match = pattern.fullmatch(text)
        if match is None or not match.group(2).strip(WS) or not match.group(3).strip(WS) or _mask_brackets(match.group(3)) is None:
            return
        scope = self._definition_scope(match.group(1), sentence)
        if scope is not None:
            self.definitions.append(Definition("D5", self._p(paragraph), match.group(2), Evidence(self._p(sentence), match.start(2), match.end(2)), scope))

    def _in_scope_node(self, element: Element) -> bool:
        return not _flag(element) and self._in_scope(element)

    def _d1_items(self, paragraph: Element) -> None:
        for item in _children(paragraph):
            if _name(item) != "Item" or _flag(item):
                continue
            box = next((child for child in _children(item) if _name(child) == "ItemSentence"), None)
            columns = _children(box) if box is not None else []
            reason = None
            first_sentence = None
            if len(columns) != 2 or any(_name(column) != "Column" for column in columns):
                reason = "COLUMN_SHAPE"
            else:
                first = _children(columns[0])
                second_ok = any(
                    _name(sentence) == "Sentence" and _active_text(sentence).strip(WS)
                    for sentence in columns[1].iter() if isinstance(sentence.tag, str) and not self._hidden_within(sentence, columns[1])
                )
                if len(first) != 1 or _name(first[0]) != "Sentence" or _flag(columns[1]) or not second_ok:
                    reason = "COLUMN_SHAPE"
                else:
                    first_sentence = first[0]
                    text = _simple_text(first_sentence)
                    if text is None:
                        reason = "MIXED_TERM"
                    elif not text.strip(WS):
                        reason = "EMPTY_TERM"
                    else:
                        self.definitions.append(Definition("D1", self._p(item), text, Evidence(self._p(first_sentence), 0, len(text)), Scope("law")))
            if reason:
                self.diagnostics.append(Diagnostic("D1", self._p(item), reason, Evidence(self._p(item), None, None)))

    def _hidden_within(self, element: Element, root: Element) -> bool:
        current: Element | None = element
        while current is not None and current is not root:
            if _flag(current):
                return True
            current = self.tree.parent.get(id(current))
        return False

    # -- references -------------------------------------------------------------

    def references_pass(self) -> None:
        if self.main is None:
            return
        for box in self.main.iter():
            if not isinstance(box.tag, str) or _name(box) not in {"ParagraphSentence", "ItemSentence"}:
                continue
            for sentence in _children(box):
                if _name(sentence) != "Sentence" or not self._in_scope(sentence) or _flag(sentence):
                    continue
                text = _simple_text(sentence)
                if text is not None:
                    self._sentence(sentence, text)

    def _sentence(self, sentence: Element, text: str) -> None:
        work = _mask_brackets(text)
        if work is None:
            return
        owner = self._p(self._owner(sentence))
        path = self._p(sentence)

        def add(rule: str, start: int, end: int, status: str, **extra: object) -> None:
            self.references.append(Reference(rule, owner, text[start:end], Evidence(path, start, end), status, **extra))

        # 1. relative expressions, before splitting on commas (protects list commas).
        rel_spans: list[tuple[int, int]] = []
        box = self.tree.parent[id(sentence)]
        if box is not None and _name(box) == "ParagraphSentence":
            # These phrases stand alone: no start-character restriction or chaining.
            connectors = ("及び", "又は", "若しくは", "並びに")
            for match in re.finditer("次の各号|当該各号", work):
                start, end = match.span()
                if (not _rel_terminal_ok(work, end)
                        or work[:start].rstrip(WS).endswith(connectors)
                        or work.startswith(connectors, end)
                        or work.startswith("に関する", end)):
                    continue
                status, payload = self._resolve_rel(sentence, _Rel(start, end, match.group(), True))
                add("R2", start, end, status, **payload)
                rel_spans.append((start, end))
        position = 0
        while position < len(work):
            covered = next((end for start, end in rel_spans if start <= position < end), None)
            if covered is not None:
                position = covered
                continue
            rel = _parse_rel(work, position) if _rel_startable(work, position) else None
            if rel is None:
                position += 1
                continue
            end = rel.end
            chained = False
            while True:
                linked = False
                for sep in _CONNECTORS:
                    if work.startswith(sep, end):
                        candidate = [token for token in _tokens(work, end + len(sep), len(work)) if token.start == end + len(sep)]
                        if candidate:
                            end, chained, linked = candidate[0].end, True, True
                            break
                if not linked:
                    break
            if chained:
                rel_spans.append((rel.start, end))
                add("U2", rel.start, end, "unresolved", reason="UNSUPPORTED_FORM")
            elif not _rel_terminal_ok(work, rel.end):
                rel_spans.append((rel.start, rel.end))
                add("U2", rel.start, rel.end, "unresolved", reason="UNSUPPORTED_FORM")
            else:
                rel_spans.append((rel.start, rel.end))
                if (not rel.supported
                        or ((rel.count is not None or rel.all_previous or rel.passage is not None)
                            and _REL_FOLLOWUP_RE.match(work, rel.end))):
                    add("U2", rel.start, rel.end, "unresolved", reason="UNSUPPORTED_FORM")
                else:
                    status, payload = self._resolve_rel(sentence, rel)
                    add("R2", rel.start, rel.end, status, **payload)
            position = end

        # 2. outer segments, split at unprotected commas/full stops.
        protected = set()
        for start, end in rel_spans:
            protected.update(range(start, end))
        segments: list[tuple[int, int]] = []
        seg_start = 0
        for index, char in enumerate(work):
            if char in "、。" and index not in protected:
                segments.append((seg_start, index))
                seg_start = index + 1
        segments.append((seg_start, len(work)))
        segments = [self._trim(work, start, end) for start, end in segments]
        segments = [(start, end) for start, end in segments if start < end]

        all_tokens = {segment: self._tokens_outside(work, segment, rel_spans) for segment in segments}
        for segment in segments:
            if self._external(work, text, segment, segments, all_tokens, rel_spans, add):
                continue
            # pieces of the segment between processed relative spans
            for piece in self._pieces(work, segment, rel_spans):
                self._general(work, piece, add)

    @staticmethod
    def _trim(work: str, start: int, end: int) -> tuple[int, int]:
        while start < end and work[start] in WS:
            start += 1
        while end > start and work[end - 1] in WS:
            end -= 1
        return start, end

    def _pieces(self, work: str, segment: tuple[int, int], rel_spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
        start, end = segment
        cuts = sorted(span for span in rel_spans if span[0] < end and span[1] > start)
        pieces, cursor = [], start
        for cut_start, cut_end in cuts:
            pieces.append((cursor, max(cursor, cut_start)))
            cursor = max(cursor, cut_end)
        pieces.append((cursor, end))
        trimmed = [self._trim(work, a, b) for a, b in pieces]
        return [(a, b) for a, b in trimmed if a < b]

    def _tokens_outside(self, work: str, segment: tuple[int, int], rel_spans: list[tuple[int, int]]) -> list[_Token]:
        found: list[_Token] = []
        for piece in self._pieces(work, segment, rel_spans):
            found.extend(_tokens(work, *piece))
        inside = any(span[0] < segment[1] and span[1] > segment[0] for span in rel_spans)
        return found + ([_Token("rel", -1, -1)] if inside else [])

    # -- step 1: X1 / X2 ----------------------------------------------------------

    def _external(self, work, text, segment, segments, all_tokens, rel_spans, add) -> bool:
        start, end = segment
        if any(span[0] < end and span[1] > start for span in rel_spans):
            return False
        name = re.compile(_LAW_NAME).match(work, start)
        if not name:
            return False
        pattern = re.compile(
            f"({_LAW_NAME}){_WS_CLASS}*({_A})"
            f"(?:{_WS_CLASS}*(及び|から){_WS_CLASS}*({_A})({_WS_CLASS}*まで)?)?"
        )
        for match in filter(None, [pattern.match(work, start, end)]):
            law_title = match.group(1)
            first_start, first_end = match.span(2)
            joiner = match.group(3)
            if joiner == "及び" and match.group(5):
                continue
            if joiner == "から" and not match.group(5):
                continue
            tail = match.end()
            if tail != end:
                if not work.startswith(_PROVISION_CLAUSE, tail):
                    continue
                if _tokens(work, tail + len(_PROVISION_CLAUSE), end):
                    return False
            if any(all_tokens[other] for other in segments if other != segment):
                return False
            if (
                law_title in _EXCLUDED_LAW_NAMES
                or law_title.startswith(_EXCLUDED_LAW_PREFIXES)
                or self.title is None
                or law_title == self.title
            ):
                return False
            title_span = match.span(1)
            first = _article_key(match.group(2))
            if joiner is None:
                add("X1", first_start, first_end, "external", citation=Citation(law_title, *title_span, first[0], first[1]))
            elif joiner == "及び":
                second_start, second_end = match.span(4)
                second = _article_key(match.group(4))
                add("X1", first_start, first_end, "external", citation=Citation(law_title, *title_span, first[0], first[1]))
                add("X1", second_start, second_end, "external", citation=Citation(law_title, *title_span, second[0], second[1]))
            else:
                last = _article_key(match.group(4))
                if (first[0],) + first[1] >= (last[0],) + last[1]:
                    return False
                add("X2", first_start, match.end(5), "external", citation=Citation(law_title, *title_span, first[0], first[1], last[0], last[1]))
            return True
        return False

    # -- steps 3-5 -------------------------------------------------------------

    def _general(self, work: str, piece: tuple[int, int], add) -> None:
        start, end = piece
        tokens = _tokens(work, start, end)
        if not tokens:
            return
        if len(tokens) >= 2:
            add("U2", start, end, "unresolved", reason="UNSUPPORTED_FORM")
            return
        token = tokens[0]
        before, after = work[start:token.start], work[token.end:end]
        if (
            token.kind in {"u2", "rel"}
            or any(before.endswith(word) for word in _ADJACENT_U2)
            or any(after.startswith(word) for word in _ADJACENT_U2)
        ):
            add("U2", start, end, "unresolved", reason="UNSUPPORTED_FORM")
            return
        if token.kind == "same_law" or (token.kind == "t" and token.start > start):
            add("U1", start, end, "unresolved", reason="SCOPE_UNCERTAIN")
            return
        if token.start > start:  # self-name reference not at the head
            return
        terminal_ok = token.end == end or (work.startswith(_PROVISION_CLAUSE, token.end))
        if not terminal_ok:
            add("U2", start, end, "unresolved", reason="UNSUPPORTED_FORM")
            return
        if token.kind == "t":
            add("R3", token.start, token.end, "unresolved", reason="SCOPE_UNCERTAIN")
            return
        self._r1(work, token, add)

    def _r1(self, work: str, token: _Token, add) -> None:
        surface = work[token.start:token.end]
        name = next(candidate for candidate in _ALL_SELF_NAMES if surface.startswith(candidate))
        if name != self.self_name:
            add("R1", token.start, token.end, "unresolved", reason="LAW_TYPE_MISMATCH")
            return
        body = surface[len(name):].removeprefix("の")
        parts = re.fullmatch(f"({_A})(?:({_P})({_I})?)?", body)
        article = _article_key(parts.group(1))
        status, payload = self._select(self.articles, article)
        if status is None and parts.group(2):
            paragraph = _num(re.fullmatch(f"第({_N})項", parts.group(2)).group(1))
            status, payload = self._select(self._kids(payload, "Paragraph"), (paragraph, ()))
            if status is None and parts.group(3):
                status, payload = self._select(self._kids(payload, "Item"), _article_key(parts.group(3)))
        if status is not None:
            add("R1", token.start, token.end, "unresolved", reason=status)
            return
        if self.tree.inactive(payload):
            add("R1", token.start, token.end, "unresolved", reason="INACTIVE_TARGET")
            return
        add("R1", token.start, token.end, "resolved", targets=(Target(self._p(payload)),))

    @staticmethod
    def _kids(element: Element, name: str) -> list[Element]:
        return [child for child in _children(element) if _name(child) == name]

    @staticmethod
    def _select(candidates: list[Element], key: tuple[int, tuple[int, ...]]):
        hits = [element for element in candidates if _num_key(element) == key]
        if not hits:
            return "NO_TARGET", None
        if len(hits) > 1:
            return "AMBIGUOUS_TARGET", None
        return None, hits[0]

    # -- R2 resolution ----------------------------------------------------------

    def _resolve_previous(self, sentence: Element, rel: _Rel) -> tuple[str, dict]:
        """Select a counted window or every preceding sibling, without skipping any."""
        level = {"条": "Article", "項": "Paragraph", "号": "Item"}[rel.origin[-1]]
        origin = self.tree.nearest(sentence, level)
        if origin is None:
            return "unresolved", {"reason": "NO_TARGET"}
        siblings = (self.articles if level == "Article"
                    else self._kids(self.tree.parent[id(origin)], level))
        if not any(origin is sibling for sibling in siblings):
            return "unresolved", {"reason": "NO_TARGET"}
        index = next(i for i, sibling in enumerate(siblings) if sibling is origin)
        count = index if rel.all_previous else rel.count
        if not count or index < count:
            reason = "RELATIVE_NOT_CONTIGUOUS" if level == "Article" else "NO_TARGET"
            return "unresolved", {"reason": reason}
        members = siblings[index - count:index]
        keys: dict[tuple[int, tuple[int, ...]], int] = {}
        for sibling in siblings:
            key = _num_key(sibling)
            if key is not None:
                keys[key] = keys.get(key, 0) + 1
        failures: set[str] = set()
        for member in members:
            key = _num_key(member)
            if key is not None and keys[key] > 1:
                failures.add("AMBIGUOUS_TARGET")
            elif key is None and rel.all_previous:
                failures.add("NO_TARGET")
            if self.tree.inactive(member):
                failures.add("INACTIVE_TARGET")
        if not rel.all_previous:
            for left, right in zip(members, members[1:] + [origin]):
                previous, current = _num_key(left), _num_key(right)
                if level == "Paragraph":
                    contiguous = (previous is not None and current is not None
                                  and not previous[1] and not current[1]
                                  and current[0] == previous[0] + 1)
                else:
                    contiguous = _contiguous(previous, current)
                if not contiguous:
                    failures.add("RELATIVE_NOT_CONTIGUOUS")
        for reason in ("AMBIGUOUS_TARGET", "NO_TARGET", "RELATIVE_NOT_CONTIGUOUS", "INACTIVE_TARGET"):
            if reason in failures:
                return "unresolved", {"reason": reason}
        return "resolved", {"targets": tuple(Target(self._p(member)) for member in members)}

    def _resolve_passage(self, paragraph: Element, passage: str) -> tuple[str, dict]:
        """Resolve sentence paths only when the whole paragraph shape is known."""
        boxes = self._kids(paragraph, "ParagraphSentence")
        if len(boxes) != 1:
            return "unresolved", {"reason": "PASSAGE_UNAVAILABLE"}
        sentences = _children(boxes[0])
        if not sentences or any(_name(sentence) != "Sentence" for sentence in sentences):
            return "unresolved", {"reason": "PASSAGE_UNAVAILABLE"}
        if passage == "各号列記以外の部分":
            if not self._kids(paragraph, "Item"):
                return "unresolved", {"reason": "PASSAGE_UNAVAILABLE"}
            selected = sentences
        else:
            if any(_attribute(sentence, "Function") not in {"main", "proviso"} for sentence in sentences):
                return "unresolved", {"reason": "PASSAGE_UNAVAILABLE"}
            wanted = "main" if passage == "本文" else "proviso"
            selected = [sentence for sentence in sentences if _attribute(sentence, "Function") == wanted]
            if not selected:
                return "unresolved", {"reason": "PASSAGE_UNAVAILABLE"}
        if self.tree.inactive(boxes[0]) or any(self.tree.inactive(sentence) for sentence in selected):
            return "unresolved", {"reason": "INACTIVE_TARGET"}
        return "resolved", {"targets": (Target(self._p(paragraph), tuple(self._p(sentence) for sentence in selected)),)}

    def _resolve_selection(self, parent: Element, rel: _Rel) -> tuple[str | None, list[Element]]:
        """Resolve all list parts before choosing a failure reason for the whole list."""
        candidates = self._kids(parent, rel.selection_level)
        chosen: list[Element] = []
        failures: set[str] = set()
        for part in rel.selection:
            low_status, low = self._select(candidates, part.low)
            if low_status:
                failures.add(low_status)
            if part.high is None:
                if low_status is None:
                    chosen.append(low)
                continue
            high_status, high = self._select(candidates, part.high)
            if high_status:
                failures.add(high_status)
            if low_status or high_status:
                continue
            first, last = candidates.index(low), candidates.index(high)
            if last < first:
                failures.add("RELATIVE_NOT_CONTIGUOUS")
                continue
            members = candidates[first:last + 1]
            for member in members:
                status, selected = self._select(candidates, _num_key(member))
                if status:
                    failures.add(status)
                elif selected is not member:
                    failures.add("AMBIGUOUS_TARGET")
            for left, right in zip(members, members[1:]):
                previous, current = _num_key(left), _num_key(right)
                if rel.selection_level == "Paragraph":
                    contiguous = (previous is not None and current is not None
                                  and not previous[1] and not current[1]
                                  and current[0] == previous[0] + 1)
                else:
                    contiguous = _contiguous(previous, current)
                if not contiguous:
                    failures.add("RELATIVE_NOT_CONTIGUOUS")
            chosen.extend(members)
        for reason in ("AMBIGUOUS_TARGET", "NO_TARGET", "RELATIVE_NOT_CONTIGUOUS"):
            if reason in failures:
                return reason, []
        return None, chosen

    def _resolve_rel(self, sentence: Element, rel: _Rel) -> tuple[str, dict]:
        def fail(reason: str) -> tuple[str, dict]:
            return "unresolved", {"reason": reason}

        if rel.count is not None or rel.all_previous:
            return self._resolve_previous(sentence, rel)
        chosen: list[Element]
        if rel.origin in {"次の各号", "当該各号"}:
            box = self.tree.parent[id(sentence)]
            paragraph = self.tree.parent[id(box)]
            if paragraph is None or _name(paragraph) != "Paragraph":
                return fail("NO_TARGET")
            chosen = self._kids(paragraph, "Item")
            if not chosen:
                return fail("NO_TARGET")
        elif rel.origin in {"前条", "次条"}:
            origin = self.tree.nearest(sentence, "Article")
            if origin is None or not any(origin is article for article in self.articles):
                return fail("NO_TARGET")
            index = next(i for i, article in enumerate(self.articles) if article is origin)
            other = index - 1 if rel.origin == "前条" else index + 1
            if other < 0 or other >= len(self.articles):
                return fail("RELATIVE_NOT_CONTIGUOUS")
            target = self.articles[other]
            pair = (_num_key(target), _num_key(origin)) if rel.origin == "前条" else (_num_key(origin), _num_key(target))
            if not _contiguous(*pair):
                return fail("RELATIVE_NOT_CONTIGUOUS")
            if rel.passage is not None:
                paragraphs = self._kids(target, "Paragraph")
                if rel.paragraph is not None:
                    status, paragraph = self._select(paragraphs, (rel.paragraph, ()))
                    if status:
                        return fail(status)
                else:
                    if len(paragraphs) != 1:
                        return fail("AMBIGUOUS_TARGET" if paragraphs else "NO_TARGET")
                    paragraph = paragraphs[0]
                chosen = [paragraph]
            elif rel.all_paragraphs:
                chosen = self._kids(target, "Paragraph")
                if not chosen:
                    return fail("NO_TARGET")
            elif rel.selection_level == "Paragraph":
                status, chosen = self._resolve_selection(target, rel)
                if status:
                    return fail(status)
            elif rel.paragraph is not None:
                status, paragraph = self._select(self._kids(target, "Paragraph"), (rel.paragraph, ()))
                if status:
                    return fail(status)
                if rel.all_items:
                    chosen = self._kids(paragraph, "Item")
                    if not chosen:
                        return fail("NO_TARGET")
                else:
                    status, chosen = self._resolve_selection(paragraph, rel)
                    if status:
                        return fail(status)
            elif rel.all_items or rel.selection_level == "Item":
                paragraphs = self._kids(target, "Paragraph")
                if len(paragraphs) != 1:
                    return fail("AMBIGUOUS_TARGET" if paragraphs else "NO_TARGET")
                items = self._kids(paragraphs[0], "Item")
                if rel.all_items:
                    if not items:
                        return fail("NO_TARGET")
                    chosen = items
                else:
                    status, chosen = self._resolve_selection(paragraphs[0], rel)
                    if status:
                        return fail(status)
            else:
                chosen = [target]
        else:
            level = "Paragraph" if rel.origin in {"前項", "次項"} else "Item"
            origin = self.tree.nearest(sentence, level)
            if origin is None:
                return fail("NO_TARGET")
            parent = self.tree.parent[id(origin)]
            siblings = self._kids(parent, level)
            index = next(i for i, sibling in enumerate(siblings) if sibling is origin)
            other = index - 1 if rel.origin[0] == "前" else index + 1
            if other < 0 or other >= len(siblings):
                return fail("NO_TARGET")
            target = siblings[other]
            pair = (_num_key(target), _num_key(origin)) if rel.origin[0] == "前" else (_num_key(origin), _num_key(target))
            if level == "Paragraph":
                ok = pair[0] is not None and pair[1] is not None and not pair[0][1] and not pair[1][1] and pair[1][0] == pair[0][0] + 1
            else:
                ok = _contiguous(*pair)
            if not ok:
                return fail("RELATIVE_NOT_CONTIGUOUS")
            if rel.all_items:
                chosen = self._kids(target, "Item")
                if not chosen:
                    return fail("NO_TARGET")
            elif rel.selection_level == "Item":
                status, chosen = self._resolve_selection(target, rel)
                if status:
                    return fail(status)
            else:
                chosen = [target]
        if any(self.tree.inactive(element) for element in chosen):
            return fail("INACTIVE_TARGET")
        if rel.passage is not None:
            return self._resolve_passage(chosen[0], rel.passage)
        chosen = list({id(element): element for element in chosen}.values())
        chosen.sort(key=lambda element: self.tree.order[id(element)])
        return "resolved", {"targets": tuple(Target(self._p(element)) for element in chosen)}

    # -- result -------------------------------------------------------------

    def result(self) -> Extraction:
        def char_key(record):
            return (record.evidence.path, record.evidence.start, record.evidence.end, record.rule_id)

        return Extraction(
            tuple(sorted(self.definitions, key=char_key)),
            tuple(sorted(self.references, key=char_key)),
            tuple(sorted(self.diagnostics, key=lambda record: (record.evidence.path, record.rule_id, record.reason))),
        )


def extract(law: Element) -> Extraction:
    """Extract stage-1 definitions, references and diagnostics from ``law``.

    ``law`` is the ``Law`` element of a tree returned by
    ``input_limits.parse_xml()`` (or built with the ordinary ElementTree API).
    ``parse_xml()`` drops comments and processing instructions; if a tree
    still has them, they are not counted in paths and are not walked, while
    their ``tail`` text remains part of the parent's character data.  The
    element is not modified.
    """
    extractor = _Extractor(law)
    extractor.definitions_pass()
    extractor.references_pass()
    return extractor.result()
