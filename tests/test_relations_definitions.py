"""Definition rules and scopes, using invented sentences and explicit paths."""

from dataclasses import FrozenInstanceError
import xml.etree.ElementTree as ET

import pytest

from jlegal_okf.relations import Definition, Evidence, Scope, extract


MP = (0, 1)
A = MP + (0,)
P = A + (0,)
I = P + (1,)
SUB = I + (1,)
S = P + (0, 0)


def _law(main, *, law_type="Act", suppl=""):
    return ET.fromstring(
        f'<Law LawType="{law_type}"><LawBody><LawTitle>甲法</LawTitle>'
        f'<MainProvision>{main}</MainProvision>{suppl}</LawBody></Law>'
    )


def _paragraph(*sentences, items=""):
    content = "".join(f"<Sentence>{text}</Sentence>" for text in sentences)
    return f'<Paragraph Num="1"><ParagraphSentence>{content}</ParagraphSentence>{items}</Paragraph>'


def _article(*sentences, items=""):
    return f'<Article Num="1">{_paragraph(*sentences, items=items)}</Article>'


def _item(sentence="", subitems=""):
    return f'<Item Num="1"><ItemSentence><Sentence>{sentence}</Sentence></ItemSentence>{subitems}</Item>'


def _subitem(*sentences, depth=1):
    content = "".join(f"<Sentence>{text}</Sentence>" for text in sentences)
    result = f'<Subitem{depth} Num="1"><Subitem{depth}Sentence>{content}</Subitem{depth}Sentence></Subitem{depth}>'
    for level in range(depth - 1, 0, -1):
        result = f'<Subitem{level} Num="1"><Subitem{level}Sentence/>{result}</Subitem{level}>'
    return result


def _record(rule, term, start, scope, *, owner=P, sentence=S):
    return Definition(rule, owner, term, Evidence(sentence, start, start + len(term)), scope)


D3_CLAUSES = [
    ("（以下「甲語」という。）", 4),
    ("甲（乙。以下「甲語」という。）", 7),
    ("甲（乙、以下「甲語」という。）", 7),
    ("甲（乙。以下単に「甲語」という。）", 9),
    ("甲（乙。以下この法律において「甲語」という。）", 15),
    ("甲（乙。以下この法律において単に「甲語」という。）", 17),
    ("甲（乙（以下「甲語」という。）を含む。）", 7),
]


@pytest.mark.parametrize("text,start", D3_CLAUSES)
def test_d3_clause_boundaries_and_law_scope(text, start):
    result = extract(_law(_article(text)))
    assert result.definitions == (_record("D3", "甲語", start, Scope("law")),)
    assert result.references == result.diagnostics == ()


NODE_SCOPES = [
    ("この編", MP + (0,)),
    ("この章", MP + (0, 0)),
    ("この節", MP + (0, 0, 0)),
    ("この款", MP + (0, 0, 0, 0)),
    ("この目", MP + (0, 0, 0, 0, 0)),
    ("この条", MP + (0, 0, 0, 0, 0, 0)),
    ("この項", MP + (0, 0, 0, 0, 0, 0, 0)),
    ("この号", MP + (0, 0, 0, 0, 0, 0, 0, 1)),
]


@pytest.mark.parametrize("surface,target", NODE_SCOPES)
def test_d3_all_eight_node_scopes(surface, target):
    text = f"甲（以下{surface}において「乙語」という。）"
    main = _article(items=_item(text))
    for tag in reversed(("Part", "Chapter", "Section", "Subsection", "Division")):
        main = f'<{tag} Num="1">{main}</{tag}>'
    owner = MP + (0, 0, 0, 0, 0, 0, 0, 1)
    assert extract(_law(main)).definitions == (
        _record("D3", "乙語", 12, Scope("node", path=target), owner=owner, sentence=owner + (0, 0)),
    )


@pytest.mark.parametrize("surface,reason", [
    ("この章", "SCOPE_UNAVAILABLE"),
    ("第二条及び第三条", "SCOPE_UNSUPPORTED"),
    (" この項 ", "SCOPE_UNSUPPORTED"),
])
def test_d3_unresolved_scopes_preserve_surface(surface, reason):
    text = f"甲（以下{surface}において「乙語」という。）"
    assert extract(_law(_article(text))).definitions == (
        _record("D3", "乙語", 9 + len(surface), Scope("unresolved", surface=surface, reason=reason)),
    )


def test_d3_two_clauses_and_nearest_ancestor():
    text = "甲（以下「乙語」という。）及び丙（以下この項において「丁語」という。）。"
    result = extract(_law(_article(text)))
    assert result.definitions == (
        _record("D3", "乙語", 5, Scope("law")),
        _record("D3", "丁語", 27, Scope("node", path=P)),
    )
    nested = _law(f'<Chapter Num="1"><Chapter Num="2">{_article("甲（以下この章において「乙語」という。）")}</Chapter></Chapter>')
    owner = MP + (0, 0, 0, 0)
    assert extract(nested).definitions == (
        _record("D3", "乙語", 12, Scope("node", path=MP + (0, 0)), owner=owner, sentence=owner + (0, 0)),
    )


@pytest.mark.parametrize("depth", range(1, 11))
def test_d3_and_d4_read_every_subdivision_but_references_do_not(depth):
    d3 = "この法律第一条。甲（以下「乙語」という。）"
    d4 = "丙語（乙をいう。）"
    owner = I + (1,) * depth
    result = extract(_law(_article(items=_item(subitems=_subitem(d3, depth=depth)))))
    assert result.definitions == (
        _record("D3", "乙語", 13, Scope("law"), owner=owner, sentence=owner + (0, 0)),
    )
    assert result.references == result.diagnostics == ()
    result = extract(_law(_article(items=_item(subitems=_subitem(d4, depth=depth)))))
    assert result.definitions == (
        _record("D4", "丙語", 0, Scope("node", path=owner), owner=owner, sentence=owner + (0, 0)),
    )
    assert result.references == result.diagnostics == ()


D3_REJECTIONS = [
    "甲（以下「乙（丙）」という。）",
    "甲（以下この章（第二条）において「乙語」という。）",
    "甲（乙以下「丙語」という。）",
    "以下「乙語」という。",
    "甲（以下「乙語」という。補足）",
    "甲（乙（以下この章）において「丙語」という。）",
    "甲（以下「乙語」という。",
    "甲（以下「乙語」という。））",
    "甲（以下「<Ruby>乙</Ruby>語」という。）",
    "甲（以下「　」という。）",
]


@pytest.mark.parametrize("text", D3_REJECTIONS)
def test_d3_rejections(text):
    assert extract(_law(_article(text))).definitions == ()


@pytest.mark.parametrize("container", ["TableStruct", "QuoteStruct", "SupplProvision", "AmendProvision", "NewProvision"])
def test_d3_excluded_containers(container):
    main = f"<{container}>{_article('甲（以下「乙語」という。）')}</{container}>"
    assert extract(_law(main)).definitions == ()
    assert extract(_law("", suppl=main)).definitions == ()


def test_d3_only_reads_direct_sentences_in_named_containers():
    law = _law(_article("甲（以下「乙語」という。）"))
    box = law.find(".//ParagraphSentence")
    sentence = box[0]
    box.remove(sentence)
    ET.SubElement(box, "Column").append(sentence)
    assert extract(law).definitions == ()


D4_CASES = [
    ("甲語（乙をいう。）", Scope("node", path=SUB)),
    ("甲語（乙をいう。以下同じ。）", Scope("law")),
    ("甲語（乙をいう。以下この法律において同じ。）", Scope("law")),
    ("甲語（乙（丙を除く。）をいう。）", Scope("node", path=SUB)),
    ("甲語（乙をいう。以下この項において同じ。）", Scope("node", path=P)),
    ("甲語（乙をいう。以下この章において同じ。）", Scope("unresolved", surface="この章", reason="SCOPE_UNAVAILABLE")),
    ("甲語（乙をいう。以下次条において同じ。）", Scope("unresolved", surface="次条", reason="SCOPE_UNSUPPORTED")),
]


@pytest.mark.parametrize("text,scope", D4_CASES)
def test_d4_full_definition_and_scope(text, scope):
    result = extract(_law(_article(items=_item(subitems=_subitem(text)))))
    assert result.definitions == (_record("D4", "甲語", 0, scope, owner=SUB, sentence=SUB + (0, 0)),)
    assert result.references == result.diagnostics == ()


def test_d4_explicit_chapter_scope():
    text = "甲語（乙をいう。以下この章において同じ。）"
    main = f'<Chapter Num="1">{_article(items=_item(subitems=_subitem(text)))}</Chapter>'
    owner = MP + (0, 0, 0, 1, 1)
    assert extract(_law(main)).definitions == (
        _record("D4", "甲語", 0, Scope("node", path=MP + (0,)), owner=owner, sentence=owner + (0, 0)),
    )


D4_REJECTIONS = [
    "甲機関（乙を除く。）",
    "甲「乙」語（丙をいう。）",
    "甲語（乙をいう。）末尾",
    "甲語（乙をいう。）（丙）",
    "甲語（乙をいう。以下この章（第二条）において同じ。）",
    "甲語（乙（丙をいう。）",
    "甲語（をいう。）",
    "　（乙をいう。）",
    "甲語（<Ruby>乙</Ruby>をいう。）",
]


@pytest.mark.parametrize("text", D4_REJECTIONS)
def test_d4_rejections(text):
    assert extract(_law(_article(items=_item(subitems=_subitem(text))))).definitions == ()


def test_d4_requires_one_sentence_and_subdivision_owner():
    text = "甲語（乙をいう。）"
    assert extract(_law(_article(items=_item(subitems=_subitem(text, text))))).definitions == ()
    assert extract(_law(_article(text, items=_item(text)))).definitions == ()


D5_CASES = [
    ("この項において「甲語」とは、乙をいう。", "D5", 8, Scope("node", path=P)),
    ("この条において、「甲語」とは乙をいう。", "D5", 9, Scope("node", path=A)),
    ("次条において「甲語」とは、乙をいう。", "D5", 7, Scope("unresolved", surface="次条", reason="SCOPE_UNSUPPORTED")),
    ("この章において「甲語」とは、乙をいう。", "D5", 8, Scope("unresolved", surface="この章", reason="SCOPE_UNAVAILABLE")),
    ("この法律において「甲語」とは、乙（丙を除く。）をいう。", "D5", 9, Scope("law")),
    ("この法律において「甲語」とは、乙「丙」をいう。", "D5", 9, Scope("law")),
    ("この法律において「甲語」とは、乙をいう。", "D2", 9, Scope("law")),
]


@pytest.mark.parametrize("text,rule,start,scope", D5_CASES)
def test_d5_scoped_quoted_definitions_and_d2_priority(text, rule, start, scope):
    assert extract(_law(_article(text))).definitions == (_record(rule, "甲語", start, scope),)


def test_d5_chapter_scope():
    text = "この章において「甲語」とは、乙（丙を除く。）をいう。"
    main = f'<Chapter Num="1">{_article(text)}</Chapter>'
    owner = MP + (0, 0, 0)
    assert extract(_law(main)).definitions == (
        _record("D5", "甲語", 8, Scope("node", path=MP + (0,)), owner=owner, sentence=owner + (0, 0)),
    )


D5_REJECTIONS = [
    "この項において「甲語」とは、乙（丙をいう。",
    "この章（第二条）において「甲語」とは、乙をいう。",
    "この項において「甲「乙」語」とは、丙をいう。",
    "この項において「　」とは、乙をいう。",
    "この項において「甲語」とは、　をいう。",
    "この項において「甲語」とは、<Ruby>乙</Ruby>をいう。",
]


@pytest.mark.parametrize("text", D5_REJECTIONS)
def test_d5_rejections(text):
    assert extract(_law(_article(text))).definitions == ()


@pytest.mark.parametrize("self_name", ["この政令", "この府令", "この省令", "この規則", "この命令"])
@pytest.mark.parametrize("rule", ["D3", "D4", "D5"])
def test_other_law_self_names_are_not_definitions(self_name, rule):
    if rule == "D3":
        main = _article(f"甲（以下{self_name}において「乙語」という。）")
    elif rule == "D4":
        main = _article(items=_item(subitems=_subitem(f"甲語（乙をいう。以下{self_name}において同じ。）")))
    else:
        main = _article(f"{self_name}において「甲語」とは、乙をいう。")
    assert extract(_law(main)).definitions == ()


@pytest.mark.parametrize("flag", ["Hide", "Delete"])
@pytest.mark.parametrize("location", ["Sentence", "container", "owner", "Law"])
@pytest.mark.parametrize("rule,placement", [("D3", "paragraph"), ("D3", "item"), ("D3", "subitem"), ("D4", "subitem"), ("D5", "paragraph")])
def test_new_rules_reject_inactive_sentence_container_and_ancestors(flag, location, rule, placement):
    text = {"D3": '甲（以下「乙語」という。）', "D4": "甲語（乙をいう。）", "D5": "この項において「甲語」とは、乙をいう。"}[rule]
    if placement == "paragraph":
        law = _law(_article(text))
        owner_tag, container_tag = "Paragraph", "ParagraphSentence"
    elif placement == "item":
        law = _law(_article(items=_item(text)))
        owner_tag, container_tag = "Item", "ItemSentence"
    else:
        law = _law(_article(items=_item(subitems=_subitem(text))))
        owner_tag, container_tag = "Subitem1", "Subitem1Sentence"
    assert len(extract(law).definitions) == 1
    container = law.find(f".//{container_tag}")
    element = {"Sentence": container[0], "container": container, "owner": law.find(f".//{owner_tag}"), "Law": law}[location]
    element.set(flag, "true")
    assert extract(law).definitions == ()


def test_scope_is_frozen_and_term_whitespace_is_preserved():
    scope = Scope("law")
    with pytest.raises(FrozenInstanceError):
        scope.kind = "node"
    assert extract(_law(_article('甲（以下「 乙語　」という。）'))).definitions == (
        _record("D3", " 乙語　", 5, scope),
    )
    text = " 甲語　（乙をいう。）"
    assert extract(_law(_article(items=_item(subitems=_subitem(text))))).definitions == (
        _record("D4", " 甲語　", 0, Scope("node", path=SUB), owner=SUB, sentence=SUB + (0, 0)),
    )
    assert extract(_law(_article('この項において「 甲語　」とは、乙をいう。'))).definitions == (
        _record("D5", " 甲語　", 8, Scope("node", path=P)),
    )


@pytest.mark.parametrize("tag", ["ParagraphSentence", "Sentence"])
@pytest.mark.parametrize("flag", ["Hide", "Delete"])
def test_d1_d2_keep_existing_sentence_activity_behavior(tag, flag):
    law = _law(_article('この法律において「甲語」とは、乙をいう。'))
    law.find(f".//{tag}").set(flag, "true")
    assert extract(law).definitions == (_record("D2", "甲語", 9, Scope("law")),)
    preamble = "この法律において、次の各号に掲げる用語の意義は、当該各号に定めるところによる。"
    item = '<Item Num="1"><ItemSentence><Column><Sentence>甲語</Sentence></Column><Column><Sentence>乙をいう。</Sentence></Column></ItemSentence></Item>'
    law = _law(_article(preamble, items=item))
    law.find(f".//{tag}").set(flag, "true")
    assert extract(law).definitions == (
        _record("D1", "甲語", 0, Scope("law"), owner=I, sentence=I + (0, 0, 0)),
    )
