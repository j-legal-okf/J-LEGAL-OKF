"""Stage-1 relations extractor: invented XML and hand-written expectations only.

Paths are element-child indices from ``Law``.  In every builder below:
``Law`` = [LawNum, LawBody]; ``LawBody`` = [LawTitle, MainProvision] (or just
[MainProvision] without a title); ``Article`` = [ArticleTitle, Paragraph...];
``Paragraph`` = [ParagraphNum, ParagraphSentence, Item...];
``Item`` = [ItemTitle, ItemSentence, ...].
"""

from __future__ import annotations

import xml.etree.ElementTree as StdET

import pytest

from jlegal_okf.input_limits import parse_xml
from jlegal_okf.relations import Citation, Definition, Diagnostic, Evidence, Extraction, Reference, Scope, Target, extract

MP = (1, 1)  # MainProvision when LawTitle is present


def law(main: str, *, title: str | None = "甲法", law_type: str = "Act", suppl: str = "") -> StdET.Element:
    head = f"<LawTitle>{title}</LawTitle>" if title is not None else ""
    xml = f'<Law LawType="{law_type}"><LawNum>令和元年法律第一号</LawNum><LawBody>{head}<MainProvision>{main}</MainProvision>{suppl}</LawBody></Law>'
    return parse_xml(xml.encode("utf-8"))


def art(num: str | None, *paras: str, attrs: str = "") -> str:
    number = f' Num="{num}"' if num is not None else ""
    return f"<Article{number}{attrs}><ArticleTitle>条</ArticleTitle>{''.join(paras)}</Article>"


def para(num: str | None, *sentences: str, items: str = "", attrs: str = "", shown: str = "", extra: str = "") -> str:
    number = f' Num="{num}"' if num is not None else ""
    body = "".join(f"<Sentence>{s}</Sentence>" for s in sentences)
    return f"<Paragraph{number}{attrs}><ParagraphNum>{shown}</ParagraphNum><ParagraphSentence>{body}</ParagraphSentence>{extra}{items}</Paragraph>"


def item(num: str | None, *sentences: str, attrs: str = "") -> str:
    number = f' Num="{num}"' if num is not None else ""
    body = "".join(f"<Sentence>{s}</Sentence>" for s in sentences)
    return f"<Item{number}{attrs}><ItemTitle>一</ItemTitle><ItemSentence>{body}</ItemSentence></Item>"


def ref(rule, owner, surface, path, start, status, *, targets=None, reason=None, citation=None):
    return Reference(rule, owner, surface, Evidence(path, start, start + len(surface)), status, targets, reason, citation)


def refs(*records) -> Extraction:
    return Extraction((), tuple(records), ())


def tg(*paths) -> tuple[Target, ...]:
    return tuple(Target(path) for path in paths)


# ---- a standard frame: Article 1 [p1], Article 2 [p1, p2], Article 3 [p1 with the sentence]

A1, A2 = MP + (0,), MP + (1,)
A2P1, A2P2 = A2 + (1,), A2 + (2,)
O = MP + (2, 1)          # owner: Article 3, Paragraph 1
S = O + (1, 0)           # the sentence


def frame(sentence: str, **kw) -> StdET.Element:
    return law(art("1", para("1", "総則。")) + art("2", para("1", "甲。"), para("2", "乙。")) + art("3", para("1", sentence)), **kw)


def U2(surface, start=0):
    return ref("U2", O, surface, S, start, "unresolved", reason="UNSUPPORTED_FORM")


def U1(surface, start=0):
    return ref("U1", O, surface, S, start, "unresolved", reason="SCOPE_UNCERTAIN")


def X1(surface, start, article, branch=(), title=("乙法", 0, 2)):
    return ref("X1", O, surface, S, start, "external", citation=Citation(*title, article, branch))


FRAME_CASES = [
    # basic R2
    ("前条の規定による。", [ref("R2", O, "前条", S, 0, "resolved", targets=tg(A2))]),
    ("前条第二項の規定による。", [ref("R2", O, "前条第二項", S, 0, "resolved", targets=tg(A2P2))]),
    ("前条各項の規定を準用する。", [ref("R2", O, "前条各項", S, 0, "resolved", targets=tg(A2P1, A2P2))]),
    ("前条の各項の規定を準用する。", [ref("R2", O, "前条の各項", S, 0, "resolved", targets=tg(A2P1, A2P2))]),
    ("前条各号の規定による。", [ref("R2", O, "前条各号", S, 0, "unresolved", reason="AMBIGUOUS_TARGET")]),
    ("前条第三項の規定による。", [ref("R2", O, "前条第三項", S, 0, "unresolved", reason="NO_TARGET")]),
    ("次条の規定による。", [ref("R2", O, "次条", S, 0, "unresolved", reason="RELATIVE_NOT_CONTIGUOUS")]),
    ("前項の規定による。", [ref("R2", O, "前項", S, 0, "unresolved", reason="NO_TARGET")]),
    # R1
    ("この法律第一条の規定により申請する。", [ref("R1", O, "この法律第一条", S, 0, "resolved", targets=tg(A1))]),
    ("この法律の第二条第二項。", [ref("R1", O, "この法律の第二条第二項", S, 0, "resolved", targets=tg(A2P2))]),
    ("この法律第九条の規定により申請する。", [ref("R1", O, "この法律第九条", S, 0, "unresolved", reason="NO_TARGET")]),
    ("この法律第一条に規定する。", [U2("この法律第一条に規定する")]),
    ("この政令第一条の規定により申請する。", [ref("R1", O, "この政令第一条", S, 0, "unresolved", reason="LAW_TYPE_MISMATCH")]),
    ("この府令第一条。", [ref("R1", O, "この府令第一条", S, 0, "unresolved", reason="LAW_TYPE_MISMATCH")]),
    ("この命令第一条。", [ref("R1", O, "この命令第一条", S, 0, "unresolved", reason="LAW_TYPE_MISMATCH")]),
    # R3 (baseline only)
    ("第三条の規定により申請する。", [ref("R3", O, "第三条", S, 0, "unresolved", reason="SCOPE_UNCERTAIN")]),
    ("第9999条。", [ref("R3", O, "第9999条", S, 0, "unresolved", reason="SCOPE_UNCERTAIN")]),
    # strict numerals: not a word form at all
    ("第１2条。", []),
    ("第０３条。", []),
    ("第一十条。", []),
    ("第一〇二条。", []),
    ("第10000条。", []),
    # X1 / X2
    ("乙法第三条。", [X1("第三条", 2, 3)]),
    ("乙法第三条及び第四条の規定により申請する。", [X1("第三条", 2, 3), X1("第四条", 7, 4)]),
    ("乙法　第三条の二。", [X1("第三条の二", 3, 3, (2,))]),
    ("乙法 第3条。", [X1("第3条", 3, 3)]),
    ("乙法第３条の１２。", [X1("第３条の１２", 2, 3, (12,))]),
    ("乙法第三条から第五条まで。", [ref("X2", O, "第三条から第五条まで", S, 2, "external", citation=Citation("乙法", 0, 2, 3, (), 5, ()))]),
    ("乙法第三条の二から第五条まで。", [ref("X2", O, "第三条の二から第五条まで", S, 2, "external", citation=Citation("乙法", 0, 2, 3, (2,), 5, ()))]),
    ("乙法第五条から第三条まで。", [U2("乙法第五条から第三条まで")]),
    ("乙法第三条から第三条まで。", [U2("乙法第三条から第三条まで")]),
    # U1 / U2
    ("同法第三条。", [U1("同法第三条")]),
    ("乙法（令和三年法律第一号）第三条。", [U1("乙法（令和三年法律第一号）第三条")]),
    ("乙法第三条及び丙法第四条。", [U2("乙法第三条及び丙法第四条")]),
    ("乙法第三条、第四条及び第五条。", [U1("乙法第三条"), U2("第四条及び第五条", 6)]),
    ("別表第一による。", [U2("別表第一による")]),
    ("附則第二条による。", [U2("附則第二条による")]),
    ("同条第二項による。", [U2("同条第二項による")]),
    ("甲法第三条。", [U1("甲法第三条")]),
    ("旧乙法第三条。", [U1("旧乙法第三条")]),
    ("甲法第三条から第五条まで。", [U2("甲法第三条から第五条まで")]),
    # Relative lists resolve as a whole; unsupported shapes remain U2.
    ("前条第一項、第二項及び第四項の規定による。", [ref("R2", O, "前条第一項、第二項及び第四項", S, 0, "unresolved", reason="NO_TARGET")]),
    ("前条第一項又は第二項の規定による。", [ref("R2", O, "前条第一項又は第二項", S, 0, "resolved", targets=tg(A2P1, A2P2))]),
    ("前条第二項から第四項までの規定による。", [ref("R2", O, "前条第二項から第四項まで", S, 0, "unresolved", reason="NO_TARGET")]),
    ("前二条の規定による。", [ref("R2", O, "前二条", S, 0, "resolved", targets=tg(A1, A2))]),
    ("前各項の規定による。", [ref("R2", O, "前各項", S, 0, "unresolved", reason="NO_TARGET")]),
    ("前項第二号の規定による。", [ref("R2", O, "前項第二号", S, 0, "unresolved", reason="NO_TARGET")]),
    ("前項各号の規定による。", [ref("R2", O, "前項各号", S, 0, "unresolved", reason="NO_TARGET")]),
    ("前条第一項各号の規定による。", [ref("R2", O, "前条第一項各号", S, 0, "unresolved", reason="NO_TARGET")]),
    ("前条ただし書の規定による。", [ref("R2", O, "前条ただし書", S, 0, "unresolved", reason="AMBIGUOUS_TARGET")]),
    ("前条第二項後段の規定による。", [U2("前条第二項後段")]),
    ("前条各項各号の規定による。", [U2("前条各項各号")]),
    ("手続は前条第一項、次条第一項による。", [U2("前条第一項、次条第一項", 3)]),
    # outside candidates
    ("（第三条）による。", []),
    ("（第三条による。", []),
    ("この規定は、適用しない。", []),
]


@pytest.mark.parametrize(("sentence", "expected"), FRAME_CASES, ids=[case[0] for case in FRAME_CASES])
def test_frame_cases(sentence, expected):
    assert extract(frame(sentence)) == refs(*expected)


# Full records captured before the relative-form expansion. Unsupported
# continuations retain the old span, including any separate generic U2 tail.
RELATIVE_REGRESSION_CASES = [
    ("前各条", [U2("前各条")]),
    ("次二条", [U2("次二条")]),
    ("次2条", [U2("次2条")]),
    ("次２条", [U2("次２条")]),
    ("前段", []),
    ("後段", []),
    ("前項第二号本文", [U2("前項第二号本文")]),
    ("前二項本文", [U2("前二項本文")]),
    ("前二項各号", [U2("前二項各号")]),
    ("前各項各号", [U2("前各項各号")]),
    ("前条各項各号", [U2("前条各項各号")]),
    ("前条第一項及び第二項本文", [U2("前条第一項及び第二項本文")]),
    ("前条第一項及び第二項ただし書", [U2("前条第一項及び第二項ただし書")]),
    ("前条第一項及び第二項各号列記以外の部分", [U2("前条第一項及び第二項各号")]),
    ("前条第一項から第二項まで本文", [U2("前条第一項から第二項まで本文")]),
    ("前条第一項から第二項までただし書", [U2("前条第一項から第二項までただし書")]),
    ("前条第一項から第二項まで各号列記以外の部分", [U2("前条第一項から第二項まで各号")]),
    ("前二項各号列記以外の部分", [U2("前二項各号")]),
    ("前各号各号列記以外の部分", [U2("前各号各号")]),
    ("同条", [U2("同条の規定による")]),
    ("同項", [U2("同項の規定による")]),
    ("同号", [U2("同号の規定による")]),
    ("前二項中", [U2("前二項")]),
    ("前二号イ", [U2("前二号")]),
    ("前二項の第一号", [U2("前二項")]),
    ("前二項、第五項", [U2("前二項")]),
    ("前項ただし書の前段", [U2("前項ただし書")]),
    ("前項本文、ただし書", [U2("前項本文")]),
    ("前項本文の各号", [U2("前項本文"), U2("の各号の規定による", 4)]),
    ("前二項及び第五条", [U2("前二項及び第五条")]),
    ("前項ただし書又は第二項ただし書", [U2("前項ただし書")]),
    ("前条本文、各号列記以外の部分", [U2("前条本文、各号")]),
    ("前項、第五項", [ref("R2", O, "前項", S, 0, "unresolved", reason="NO_TARGET")]),
    # L deliberately extends the old span ending at 各号 through 部分.
    ("前項各号列記以外の部分本文", [U2("前項各号列記以外の部分")]),
    ("前項各号列記以外の部分及び第五条", [U2("前項各号列記以外の部分及び第五条")]),
    ("前条第一項各号列記以外の部分及び第五条", [U2("前条第一項各号列記以外の部分及び第五条")]),
]


@pytest.mark.parametrize(("expression", "expected"), RELATIVE_REGRESSION_CASES,
                         ids=[case[0] for case in RELATIVE_REGRESSION_CASES])
def test_relative_regression_records(expression, expected):
    assert extract(frame(expression + "の規定による。")) == refs(*expected)


@pytest.mark.parametrize("number", ["一", "1", "１"])
@pytest.mark.parametrize(("direction", "level", "recognized"), [
    ("前", "条", True), ("前", "項", True), ("前", "号", True),
    ("次", "条", True), ("次", "項", False), ("次", "号", False),
])
def test_relative_one_keeps_baseline_records(number, direction, level, recognized):
    expression = direction + number + level
    expected = refs(U2(expression)) if recognized else refs()
    assert extract(frame(expression + "の規定による。")) == expected


@pytest.mark.parametrize("head", [
    "前条", "次条", "前項", "次項", "前号", "次号", "前条第二項",
    "前項第二号", "前条各項", "前項各号",
])
@pytest.mark.parametrize("passage", ["前段", "後段"])
def test_relative_front_and_back_passages_remain_unsupported(head, passage):
    expression = head + passage
    assert extract(frame(expression + "の規定による。")) == refs(U2(expression))


@pytest.mark.parametrize("head", ["前号", "次号", "前条各項", "前項各号", "前項第二号"])
@pytest.mark.parametrize("passage", ["本文", "ただし書"])
def test_item_and_each_passages_remain_unsupported(head, passage):
    expression = head + passage
    assert extract(frame(expression + "の規定による。")) == refs(U2(expression))


@pytest.mark.parametrize(("expression", "surface"), [
    ("前号各号列記以外の部分", "前号各号"),
    ("次号各号列記以外の部分", "次号各号"),
    ("前条各項各号列記以外の部分", "前条各項各号"),
    ("前項各号各号列記以外の部分", "前項各号各号列記以外の部分"),
    ("前項第二号各号列記以外の部分", "前項第二号各号列記以外の部分"),
])
def test_other_excluding_item_passages_keep_baseline_spans(expression, surface):
    assert extract(frame(expression + "の規定による。")) == refs(U2(surface))


@pytest.mark.parametrize("prefix", ["甲", "第", "同"])
@pytest.mark.parametrize("head", ["前二項", "前各項", "前項本文", "前項各号列記以外の部分"])
def test_new_relative_forms_require_a_valid_start(prefix, head):
    expression = prefix + head + "の規定による"
    assert extract(frame(expression + "。")) == refs(U2(expression))


@pytest.mark.parametrize("head", ["前二条", "前二項", "前二号", "前各項", "前各号"])
@pytest.mark.parametrize(("continuation", "matched"), [
    ("第一項", "第一項"), ("第一号", "第一号"),
    ("各項", "各項"), ("各号", "各号"),
    ("各号列記以外の部分", "各号"), ("ただし書", "ただし書"),
    ("本文", "本文"), ("前段", "前段"), ("後段", "後段"),
    ("の第一項", ""), ("の第一号", ""),
    ("の各項", "の各項"), ("の各号", "の各号"),
    ("の各号列記以外の部分", "の各号"), ("のただし書", "のただし書"),
    ("の本文", "の本文"), ("の前段", "の前段"), ("の後段", "の後段"),
])
def test_relative_plural_continuations_keep_baseline_records(head, continuation, matched):
    assert extract(frame(head + continuation + "の規定による。")) == refs(U2(head + matched))


@pytest.mark.parametrize("head", [
    "前条本文", "前項ただし書", "前条第二項本文", "前項各号列記以外の部分",
])
@pytest.mark.parametrize(("continuation", "extra"), [
    ("第一項", None), ("第一号", None), ("各項", None),
    ("各号", "各号の規定による"),
    ("各号列記以外の部分", "各号列記以外の部分の規定による"),
    ("ただし書", None), ("本文", None), ("前段", None), ("後段", None),
    ("の第一項", None), ("の第一号", None), ("の各項", None),
    ("の各号", "の各号の規定による"),
    ("の各号列記以外の部分", "の各号列記以外の部分の規定による"),
    ("のただし書", None), ("の本文", None), ("の前段", None), ("の後段", None),
])
def test_relative_passage_continuations_remain_unsupported(head, continuation, extra):
    expected = [U2(head)]
    if extra is not None:
        expected.append(U2(extra, len(head)))
    assert extract(frame(head + continuation + "の規定による。")) == refs(*expected)


@pytest.mark.parametrize("head", [
    "前二条", "前二項", "前二号", "前各項", "前各号",
    "前条本文", "前項ただし書", "前条第二項本文", "前項各号列記以外の部分",
])
@pytest.mark.parametrize("connector", ["若しくは", "並びに", "及び", "又は", "、"])
@pytest.mark.parametrize(("continuation", "matched"), [
    ("第五項", ""), ("第五号", ""), ("ただし書", ""),
    ("本文", ""), ("前段", ""), ("後段", ""),
    ("各号列記以外の部分", "各号"),
])
def test_relative_connector_continuations_keep_chaining_priority(head, connector, continuation, matched):
    surface = head + connector + matched if matched else head
    assert extract(frame(head + connector + continuation + "の規定による。")) == refs(U2(surface))


def test_coordinates_repeat_and_non_bmp():
    sentence = "\U00020bb7、前条の規定による。前条の規定による。"
    result = extract(frame(sentence))
    assert result == refs(
        ref("R2", O, "前条", S, 2, "resolved", targets=tg(A2)),
        ref("R2", O, "前条", S, 11, "resolved", targets=tg(A2)),
    )
    for record in result.references:
        assert sentence[record.evidence.start:record.evidence.end] == record.surface


def test_full_width_digits_slice():
    sentence = "乙法第３条。"
    (record,) = extract(frame(sentence)).references
    assert sentence[record.evidence.start:record.evidence.end] == "第３条"


# ---- R2 structure


def test_previous_article_across_chapters():
    main = (
        "<Chapter Num=\"1\"><ChapterTitle>第一章</ChapterTitle>" + art("1", para("1", "総則。")) + "</Chapter>"
        "<Chapter Num=\"2\"><ChapterTitle>第二章</ChapterTitle>" + art("2", para("1", "前条の規定による。")) + "</Chapter>"
    )
    owner = MP + (1, 1, 1)
    assert extract(law(main)) == refs(ref("R2", owner, "前条", owner + (1, 0), 0, "resolved", targets=tg(MP + (0, 1))))


@pytest.mark.parametrize(
    ("nums", "reason_or_target"),
    [
        (("3", "3_2"), 0),                       # 本条 → の二
        (("3_2", "3_3"), 0),                     # 一段枝番の連番
        (("3_2", "4"), 0),                       # 枝番 → 次の本条
        (("1", "3"), "RELATIVE_NOT_CONTIGUOUS"),  # 欠番
        (("3_2_1", "3_3"), "RELATIVE_NOT_CONTIGUOUS"),  # 多段枝番
        (("3", "3-2"), "RELATIVE_NOT_CONTIGUOUS"),  # 無効な Num 表記
        (("1", "0002"), "RELATIVE_NOT_CONTIGUOUS"),  # 先頭ゼロ
    ],
)
def test_previous_article_contiguity(nums, reason_or_target):
    main = art(nums[0], para("1", "前。")) + art(nums[1], para("1", "前条の規定による。"))
    owner = MP + (1, 1)
    expected = (
        ref("R2", owner, "前条", owner + (1, 0), 0, "resolved", targets=tg(MP + (0,)))
        if reason_or_target == 0
        else ref("R2", owner, "前条", owner + (1, 0), 0, "unresolved", reason=reason_or_target)
    )
    assert extract(law(main)) == refs(expected)


def test_previous_article_from_the_first_article():
    owner = MP + (0, 1)
    assert extract(law(art("1", para("1", "前条の規定による。")))) == refs(
        ref("R2", owner, "前条", owner + (1, 0), 0, "unresolved", reason="RELATIVE_NOT_CONTIGUOUS")
    )


def test_hidden_previous_article_is_not_skipped():
    main = art("1", para("1", "一。")) + art("2", para("1", "二。"), attrs=' Hide="true"') + art("3", para("1", "前条の規定による。"))
    owner = MP + (2, 1)
    assert extract(law(main)) == refs(ref("R2", owner, "前条", owner + (1, 0), 0, "unresolved", reason="INACTIVE_TARGET"))


def test_paragraphs_directly_under_main_provision():
    main = para("1", "一。") + para("2", "前項の規定による。") + para("3", "前条の規定による。")
    assert extract(law(main)) == refs(
        ref("R2", MP + (1,), "前項", MP + (1, 1, 0), 0, "resolved", targets=tg(MP + (0,))),
        ref("R2", MP + (2,), "前条", MP + (2, 1, 0), 0, "unresolved", reason="NO_TARGET"),
    )


def test_previous_and_next_items():
    items = item("1", "一。") + item("2", "前号の規定による。") + item("3", "次号。")
    main = art("1", para("1", "柱書。", items=items))
    p = MP + (0, 1)
    i2, i3 = p + (3,), p + (4,)
    assert extract(law(main)) == refs(
        ref("R2", i2, "前号", i2 + (1, 0), 0, "resolved", targets=tg(p + (2,))),
        ref("R2", i3, "次号", i3 + (1, 0), 0, "unresolved", reason="NO_TARGET"),
    )


def test_previous_item_directly_under_article():
    main = "<Article Num=\"1\"><ArticleTitle>条</ArticleTitle>" + item("1", "一。") + item("2", "前号の規定による。") + "</Article>"
    a = MP + (0,)
    assert extract(law(main)) == refs(ref("R2", a + (2,), "前号", a + (2, 1, 0), 0, "resolved", targets=tg(a + (1,))))


def test_next_paragraph():
    main = art("1", para("1", "次項の規定による。"), para("2", "二。"))
    p1 = MP + (0, 1)
    assert extract(law(main)) == refs(ref("R2", p1, "次項", p1 + (1, 0), 0, "resolved", targets=tg(MP + (0, 2))))


def test_previous_article_paragraph_item():
    prev = art("2", para("1", "柱書。", items=item("1", "一。") + item("2", "二。")), para("2", "二項。", items=item("3", "三。")))
    main = art("1", para("1", "x。")) + prev + art("3", para("1", "前条第一項第二号の規定による。", "前条第一項第三号の規定による。"))
    owner = MP + (2, 1)
    assert extract(law(main)) == refs(
        ref("R2", owner, "前条第一項第二号", owner + (1, 0), 0, "resolved", targets=tg(MP + (1, 1, 3))),
        ref("R2", owner, "前条第一項第三号", owner + (1, 1), 0, "unresolved", reason="NO_TARGET"),
    )


@pytest.mark.parametrize("shown", ["", "１"])
def test_items_of_a_single_paragraph_article(shown):
    prev = art("2", para("1", "柱書。", shown=shown, items=item("1", "一。") + item("2", "二。")))
    main = art("1", para("1", "x。")) + prev + art("3", para("1", "前条各号の規定による。", "前条第二号の規定による。"))
    owner = MP + (2, 1)
    p = MP + (1, 1)
    assert extract(law(main)) == refs(
        ref("R2", owner, "前条各号", owner + (1, 0), 0, "resolved", targets=tg(p + (2,), p + (3,))),
        ref("R2", owner, "前条第二号", owner + (1, 1), 0, "resolved", targets=tg(p + (3,))),
    )


@pytest.mark.parametrize("attrs", ["", ' Num="bad"', ' Num="²"', ' Num="誤二条"'])
def test_paragraph_numbers_come_from_the_num_attribute_only(attrs):
    prev = "<Article Num=\"2\"><ArticleTitle>条</ArticleTitle>" + para("1", "一。") + f"<Paragraph{attrs}><ParagraphNum>二</ParagraphNum><ParagraphSentence><Sentence>二。</Sentence></ParagraphSentence></Paragraph></Article>"
    main = art("1", para("1", "x。")) + prev + art("3", para("1", "前条第二項の規定による。"))
    owner = MP + (2, 1)
    assert extract(law(main)) == refs(ref("R2", owner, "前条第二項", owner + (1, 0), 0, "unresolved", reason="NO_TARGET"))


# ---- R1 structure


def test_r1_ambiguity_inactive_and_levels():
    main = (
        art("1", para("1", "この法律第三条の規定により申請する。", "この法律第四条。", "この法律第五条第一項第二号。", "この法律第五条第一項第三号。"))
        + art("3", para("1", "a。"))
        + art("3", para("1", "b。"))
        + art("4", para("1", "c。"), attrs=' Delete="true"')
        + art("5", para("1", "d。", items=item("1", "一。") + item("2", "二。")), para("2", "e。", items=item("3", "三。")))
    )
    owner = MP + (0, 1)
    s = owner + (1,)
    assert extract(law(main)) == refs(
        ref("R1", owner, "この法律第三条", s + (0,), 0, "unresolved", reason="AMBIGUOUS_TARGET"),
        ref("R1", owner, "この法律第四条", s + (1,), 0, "unresolved", reason="INACTIVE_TARGET"),
        ref("R1", owner, "この法律第五条第一項第二号", s + (2,), 0, "resolved", targets=tg(MP + (4, 1, 3))),
        ref("R1", owner, "この法律第五条第一項第三号", s + (3,), 0, "unresolved", reason="NO_TARGET"),
    )


def test_r1_targets_come_from_the_main_provision_only():
    suppl = "<SupplProvision><SupplProvisionLabel>附則</SupplProvisionLabel>" + art("1", para("1", "前条の規定による。")) + "</SupplProvision>"
    main = art("2", para("1", "この法律第一条。")) + art("1", para("1", "x。"))
    owner = MP + (0, 1)
    assert extract(law(main, suppl=suppl)) == refs(
        ref("R1", owner, "この法律第一条", owner + (1, 0), 0, "resolved", targets=tg(MP + (1,)))
    )


@pytest.mark.parametrize(
    ("law_type", "name"),
    [("Act", "この法律"), ("CabinetOrder", "この政令"), ("MinisterialOrdinance", "この省令"), ("Rule", "この規則")],
)
def test_self_names_follow_law_type(law_type, name):
    main = art("1", para("1", f"{name}第一条。"))
    owner = MP + (0, 1)
    assert extract(law(main, law_type=law_type)) == refs(
        ref("R1", owner, f"{name}第一条", owner + (1, 0), 0, "resolved", targets=tg(MP + (0,)))
    )


# ---- titles


def test_no_title_and_padded_title():
    main = art("1", para("1", "乙法第三条。"))
    no_title_owner = (1, 0, 0, 1)
    assert extract(law(main, title=None)) == refs(
        ref("U1", no_title_owner, "乙法第三条", no_title_owner + (1, 0), 0, "unresolved", reason="SCOPE_UNCERTAIN")
    )
    padded = law(art("1", para("1", "甲法第三条。")), title="　甲法　")
    owner = MP + (0, 1)
    assert extract(padded) == refs(ref("U1", owner, "甲法第三条", owner + (1, 0), 0, "unresolved", reason="SCOPE_UNCERTAIN"))


# ---- exclusions


def test_table_and_quote_structures_are_not_scanned():
    inner = para("1", "前条の規定による。")
    table = f"<TableStruct><Table><TableRow><TableColumn>{inner}</TableColumn></TableRow></Table></TableStruct>"
    quote = f"<Sentence>引用<QuoteStruct>{inner}</QuoteStruct></Sentence>"
    p3 = f'<Paragraph Num="1"><ParagraphNum/><ParagraphSentence><Sentence>前条の規定による。</Sentence></ParagraphSentence>{table}</Paragraph>'
    p4 = f'<Paragraph Num="1"><ParagraphNum/><ParagraphSentence><Sentence>前条の規定による。</Sentence>{quote}</ParagraphSentence></Paragraph>'
    main = art("1", para("1", "x。")) + art("2", p3) + art("3", p4)
    o3, o4 = MP + (1, 1), MP + (2, 1)
    assert extract(law(main)) == refs(
        ref("R2", o3, "前条", o3 + (1, 0), 0, "resolved", targets=tg(MP + (0,))),
        ref("R2", o4, "前条", o4 + (1, 0), 0, "resolved", targets=tg(MP + (1,))),
    )


def test_supplementary_provisions_are_not_scanned():
    suppl = "<SupplProvision>" + art("1", para("1", "前条の規定による。", "この法律第一条。")) + "</SupplProvision>"
    assert extract(law(art("1", para("1", "x。")), suppl=suppl)) == Extraction()


def test_deleted_element_before_the_target_is_still_counted():
    main = art("1", para("1", "x。"), attrs=' Delete="true"') + art("2", para("1", "y。")) + art("3", para("1", "前条の規定による。"))
    owner = MP + (2, 1)
    assert extract(law(main)) == refs(ref("R2", owner, "前条", owner + (1, 0), 0, "resolved", targets=tg(MP + (1,))))


# ---- definitions

D1_PREAMBLES = [
    "この法律において、次の各号に掲げる用語の意義は、当該各号に定めるところによる。",
    "この法律において、次の各号に掲げる用語の意義は、それぞれ当該各号に定めるところによる。",
    "この法律において次の各号に掲げる用語の意義は当該各号に定めるところによる。",
]


def col_item(num: str, first: str, second: str, attrs: str = "") -> str:
    return f'<Item Num="{num}"{attrs}><ItemTitle>一</ItemTitle><ItemSentence><Column><Sentence>{first}</Sentence></Column><Column>{second}</Column></ItemSentence></Item>'


@pytest.mark.parametrize("preamble", D1_PREAMBLES)
def test_d1_definitions(preamble):
    items = col_item("1", "処分", "<Sentence>行政庁の処分をいう。</Sentence>") + col_item("2", "申請", "<Sentence>求める行為をいう。</Sentence>")
    p = MP + (0, 1)
    i1, i2 = p + (2,), p + (3,)
    result = extract(law(art("2", para("1", preamble, items=items))))
    assert result.definitions == (
        Definition("D1", i1, "処分", Evidence(i1 + (1, 0, 0), 0, 2), Scope("law")),
        Definition("D1", i2, "申請", Evidence(i2 + (1, 0, 0), 0, 2), Scope("law")),
    )
    assert result.diagnostics == ()
    s = p + (1, 0)
    assert result.references == tuple(
        ref("R2", p, surface, s, preamble.index(surface), "resolved", targets=tg(i1, i2))
        for surface in ("次の各号", "当該各号")
    )


def test_d1_preamble_references_without_items_have_no_target():
    preamble = D1_PREAMBLES[0]
    p = MP + (0, 1)
    s = p + (1, 0)
    result = extract(law(art("2", para("1", preamble))))
    r2 = lambda surface, start: ref("R2", p, surface, s, start, "unresolved", reason="NO_TARGET")
    assert result.references == (r2("次の各号", 9), r2("当該各号", 24))


def test_d1_diagnostics_and_ruby():
    items = (
        col_item("1", "処分", "<Sentence>ok。</Sentence>")                                   # D1
        + '<Item Num="2"><ItemTitle>二</ItemTitle><ItemSentence><Sentence>一列だけ</Sentence></ItemSentence></Item>'  # COLUMN_SHAPE
        + col_item("3", "空欄", "<Sentence>　 </Sentence>")                              # COLUMN_SHAPE (blank second column)
        + col_item("4", "<Ruby>乙<Rt>おつ</Rt></Ruby>", "<Sentence>ok。</Sentence>")          # MIXED_TERM
        + col_item("5", "<Ruby>乙<Rt>おつ</Rt></Ruby>", "<Sentence> </Sentence>")             # COLUMN_SHAPE wins
        + col_item("6", "　\t", "<Sentence>ok。</Sentence>")                             # EMPTY_TERM
        + col_item("7", "丙", '<Sentence><Ruby Hide="true">乙</Ruby></Sentence>')            # COLUMN_SHAPE (hidden only)
        + col_item("8", "丁", "<Sentence><Ruby>乙<Rt>おつ</Rt></Ruby></Sentence>")           # D1 (ruby-only second column)
        + col_item("9", "戊", "<Sentence>x。</Sentence>", attrs=' Delete="true"')            # skipped
    )
    p = MP + (0, 1)
    item_path = lambda k: p + (1 + k,)
    diag = lambda k, reason: Diagnostic("D1", item_path(k), reason, Evidence(item_path(k), None, None))
    result = extract(law(art("2", para("1", D1_PREAMBLES[0], items=items))))
    assert Extraction(result.definitions, (), result.diagnostics) == Extraction(
        (
            Definition("D1", item_path(1), "処分", Evidence(item_path(1) + (1, 0, 0), 0, 2), Scope("law")),
            Definition("D1", item_path(8), "丁", Evidence(item_path(8) + (1, 0, 0), 0, 1), Scope("law")),
        ),
        (),
        (
            diag(2, "COLUMN_SHAPE"),
            diag(3, "COLUMN_SHAPE"),
            diag(4, "MIXED_TERM"),
            diag(5, "COLUMN_SHAPE"),
            diag(6, "EMPTY_TERM"),
            diag(7, "COLUMN_SHAPE"),
        ),
    )


def test_two_column_items_without_the_preamble_are_ignored():
    items = col_item("1", "処分", "<Sentence>ok。</Sentence>")
    p = MP + (0, 1)
    assert extract(law(art("2", para("1", "次の各号に掲げる。", items=items)))) == refs(
        ref("R2", p, "次の各号", p + (1, 0), 0, "resolved", targets=tg(p + (2,)))
    )


def test_d2_and_its_rejections():
    sentences = (
        "この法律において「行政指導」とは、指導をいう。",
        "この法律において「「入れ子」」とは、指導をいう。",
        "この政令において「命令」とは、命令をいう。",
        "この府令において「府令」とは、府令をいう。",
    )
    p = MP + (0, 1)
    assert extract(law(art("2", para("1", *sentences)))) == Extraction(
        (Definition("D2", p, "行政指導", Evidence(p + (1, 0), 9, 13), Scope("law")),), (), ()
    )


def test_d2_for_a_cabinet_order():
    p = MP + (0, 1)
    sentence = "この政令において「命令」とは、命令をいう。"
    assert extract(law(art("2", para("1", sentence)), law_type="CabinetOrder")) == Extraction(
        (Definition("D2", p, "命令", Evidence(p + (1, 0), 9, 11), Scope("law")),), (), ()
    )


def test_same_term_twice_and_deleted_ancestor():
    sentence = "この法律において「処分」とは、処分をいう。"
    main = art("1", para("1", sentence)) + art("2", para("1", sentence)) + art("3", para("1", sentence), attrs=' Delete="true"')
    p1, p2 = MP + (0, 1), MP + (1, 1)
    assert extract(law(main)) == Extraction(
        (
            Definition("D2", p1, "処分", Evidence(p1 + (1, 0), 9, 11), Scope("law")),
            Definition("D2", p2, "処分", Evidence(p2 + (1, 0), 9, 11), Scope("law")),
        ),
        (),
        (),
    )


# ---- contract properties


def _ints(value) -> bool:
    return type(value) is int


def test_strict_int_types():
    main = (
        art("1", para("1", "この法律において「処分」とは、処分をいう。"))
        + art("2", para("1", D1_PREAMBLES[0], items=col_item("1", "申請", "<Sentence>x。</Sentence>") + col_item("2", "<Ruby>乙</Ruby>", "<Sentence>x。</Sentence>")))
        + art("3", para("1", "前条の規定による。", "乙法第三条から第五条まで。"))
    )
    result = extract(law(main))
    assert result.definitions and result.references and result.diagnostics
    for record in result.definitions + result.references:
        assert all(map(_ints, record.owner + record.evidence.path))
        assert _ints(record.evidence.start) and _ints(record.evidence.end)
    for record in result.references:
        for target in record.targets or ():
            assert all(map(_ints, target.path))
        if record.citation:
            c = record.citation
            assert all(map(_ints, (c.title_start, c.title_end, c.article, *c.branch)))
            assert c.end_article is None or _ints(c.end_article)
    for record in result.diagnostics:
        assert all(map(_ints, record.owner + record.evidence.path))
        assert record.evidence.start is None and record.evidence.end is None


def test_comments_and_processing_instructions_do_not_shift_paths():
    plain = frame("この法律第一条。")
    other = frame("この法律第一条。")
    main = other.find("LawBody/MainProvision")
    main.insert(0, StdET.Comment("c"))
    main.insert(0, StdET.ProcessingInstruction("pi", "x"))
    sentence = other.find("LawBody/MainProvision/Article[3]/Paragraph/ParagraphSentence/Sentence")
    sentence.text = "この法律第"
    comment = StdET.Comment("split")
    comment.tail = "一条。"
    sentence.append(comment)
    expected = refs(ref("R1", O, "この法律第一条", S, 0, "resolved", targets=tg(A1)))
    assert extract(plain) == expected
    assert extract(other) == expected


def test_deterministic_and_does_not_mutate():
    tree = law(art("1", para("1", "x。"), attrs=' Delete="true"') + art("2", para("1", "前条の規定による。", "乙法第三条。")))
    before = StdET.tostring(tree)
    first = extract(tree)
    second = extract(tree)
    assert first == second
    assert StdET.tostring(tree) == before
    paths = [(r.evidence.path, r.evidence.start, r.evidence.end, r.rule_id) for r in first.references]
    assert paths == sorted(paths)


# ---- audit-3 additions


def test_r1_duplicate_article_is_ambiguous_even_if_only_one_has_the_paragraph():
    # Uniqueness is required at every level, starting with the article.
    dup_a = '<Article Num="3"><ArticleTitle>条</ArticleTitle>' + para("1", "a。") + "</Article>"
    dup_b = '<Article Num="3"><ArticleTitle>条</ArticleTitle>' + para("2", "b。") + "</Article>"
    main = art("1", para("1", "この法律第三条第一項の規定により申請する。")) + dup_a + dup_b
    owner = MP + (0, 1)
    assert extract(law(main)) == refs(
        ref("R1", owner, "この法律第三条第一項", owner + (1, 0), 0, "unresolved", reason="AMBIGUOUS_TARGET")
    )


def test_whitespace_set_excludes_nbsp():
    # Plan rule 13: blank = XML whitespace + U+3000 only; NBSP is content.
    items = col_item("1", "\u00a0", "<Sentence>x。</Sentence>")
    p = MP + (0, 1)
    i1 = p + (2,)
    result = extract(law(art("2", para("1", D1_PREAMBLES[0], items=items))))
    assert result.definitions == (Definition("D1", i1, "\u00a0", Evidence(i1 + (1, 0, 0), 0, 1), Scope("law")),)
    assert result.diagnostics == ()
    d2 = extract(law(art("2", para("1", "この法律において「\u00a0」とは、\u00a0をいう。", "この法律において「\u3000」とは、指導をいう。"))))
    assert d2.definitions == (Definition("D2", p, "\u00a0", Evidence(p + (1, 0), 9, 10), Scope("law")),)


def test_very_long_num_attributes_are_valid_and_contiguous():
    first = "1" * 5000
    second = "1" * 4999 + "2"
    main = art(first, para("1", "x。")) + art(second, para("1", "前条の規定による。"))
    owner = MP + (1, 1)
    assert extract(law(main)) == refs(ref("R2", owner, "前条", owner + (1, 0), 0, "resolved", targets=tg(MP + (0,))))
