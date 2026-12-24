"""OKF v0.3 syntax, trust, safety and independently resealed artifacts."""
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil

import pytest
import yaml

from jlegal_okf.assurance.conformance import _listed_targets, _profile, check_okf_format, local_target, trust_tier, _frontmatter
from jlegal_okf.legal_okf import LegalOKFError, _DERIVED_BODY, _concept, export_okf, validate_okf
from jlegal_okf.okf_format import split_document
from jlegal_okf.pipeline import compile_corpus

CATALOG = Path(__file__).resolve().parents[1] / "examples/conformance"
CASE = json.loads((CATALOG / "cases.json").read_bytes())["cases"][0]
STAMP = CASE["converted_at"]


def test_core_types_and_exact_delimiters():
    raw = "---\r\na: [yes, OFF, 2026-01-01, 012, 0o14, 1e2, true, NULL]\r\n---\r\n\r\nA\rB\r\n"
    front, body = split_document(raw)
    assert _frontmatter(raw.encode()) == (front, body)
    assert front["a"] == ["yes", "OFF", "2026-01-01", 12, 12, 100.0, True, None]
    assert body == "A\rB\r\n"
    values = ["0o17", "1e4", "true", "01", "yes", "null", "2026-12-22", "A\x85B", "x\u2028y"]
    assert split_document(_concept({"keys": values}, "").decode())[0]["keys"] == values
    for bad in (" ---\ntype: x\n---", "---\ntype: x\n--- ", "---\ntype: x\x85---\n"):
        with pytest.raises(ValueError):
            split_document(bad)


@pytest.mark.parametrize("value", ["item: !<tag:yaml.org,2002:other:str> true", "type: x\ntype: y", "generated: {by: a, by: b}",
                                    "nested: [!!bool yes]", "nested: !!int 0o9", "verified: &a [*a]"])
def test_bad_yaml_rejected(tmp_path, value):
    (tmp_path / "concept.md").write_text("---\n" + value + "\n---\n")
    with pytest.raises((ValueError, yaml.YAMLError)):
        split_document((tmp_path / "concept.md").read_text())
    assert check_okf_format(tmp_path) == ["OKF_DOCUMENT"]


def test_nonconcepts_assets_and_extensions(tmp_path):
    (tmp_path / "README.md").write_text("notes")
    (tmp_path / "notes.md").write_text("---\ntitle: Plain\n---\n")
    (tmp_path / ".ignore.md").write_text("---\n[\n")
    (tmp_path / "data.bin").write_bytes(b"\xff")
    (tmp_path / "index.md").write_text('---\nokf_version: "0.3"\nx-other: 1\n---\n# Listing\n')
    (tmp_path / "x.md").write_text("---\ntype: Example\nsources: {resource: missing, x-demo: on}\n---\n")
    assert check_okf_format(tmp_path) == []
    (tmp_path / "log.md").write_text("## 2026-01-01\n## 2026-02-02\n")
    assert check_okf_format(tmp_path) == ["OKF_DOCUMENT"]


@pytest.mark.parametrize("target,expected", [
    ("../index.md", "index.md"), ("item%20one.md#part", "source/item one.md"),
    ("/references/source.xml", "references/source.xml"), ("#part", "source/x.md"),
    ("../../other", None), ("%2e%2e/%2e%2e/other", None), ("//host/name", None),
    ("manifest.json/", "source/manifest.json/"), ("/manifest.json/.", "manifest.json/"), ("/a/b/..", "a/"), ("/", ""),
    ("https://example.org/a", None), ("jlegal://law/id", None), ("..%5Cname", None),
])
def test_targets(target, expected):
    assert local_target("source/x.md", target) == expected


@pytest.mark.parametrize("actor,tier", [
    ("human:a", "human-reviewed"), ("team:a", "machine-confirmed"),
    ("process:a", "machine-confirmed"), ("future:a", "machine-confirmed"),
    ("checker/3", "machine-confirmed"), ("human:", "unverified"),
])
def test_only_current_verifications_count(actor, tier):
    old = {"by": "human:previous", "at": "2026-08-08T23:59:59Z"}
    current = {"by": actor, "at": "2026-08-09T09:00:00+09:00"}
    data = {"generated": {"by": "tool/1", "at": STAMP}, "verified": [old, current]}
    assert trust_tier(data) == tier
    assert data["verified"] == [old, current]
    assert trust_tier({"verified": current}) == tier


def test_trust_precision_and_bad_dates():
    event = {"by": "human:r", "at": "2026-08-09T00:00:00.0000001Z"}
    for at in ["2026-08-09T00:00:00.0000002Z", "invalid", "2026-08-09T00:00:00+00:60"]:
        assert trust_tier({"generated": {"by": "a/1", "at": at}, "verified": event}) == "unverified"
    assert trust_tier({"verified": dict(event, at=date(2026, 1, 1))}) == "human-reviewed"


def reseal(root, *added):
    path = root / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["files"] = sorted(manifest["files"] + [{"path": name} for name in added], key=lambda e: e["path"])
    for entry in manifest["files"]:
        entry["sha256"] = sha256((root / entry["path"]).read_bytes()).hexdigest()
    path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")


def profile_codes(root):
    return _profile(root, json.loads((CATALOG / CASE["expected"]).read_bytes()), CASE)[0]


@pytest.fixture(scope="module")
def original(tmp_path_factory):
    root = tmp_path_factory.mktemp("okf03")
    source = CATALOG / CASE["source"]
    corpus = root / "corpus"
    compile_corpus(source, adapter="egov_xml", mapping={"law_id": CASE["official_law_id"]},
                   corpus_id=CASE["corpus_id"], converted_at=STAMP, out_dir=corpus)
    export_okf(corpus / "corpus.jsonl", corpus / "manifest.json", root / "bundle", source=source)
    return root / "bundle"


@pytest.mark.parametrize("file,before,after", [
    ("index.md", '"0.3"', '"0.2"'), ("index.md", "references/source.xml", "../elsewhere"),
    ("derived/knowledge.md", "verified: []", "verified: [{by: 'human:someone', at: '2026-12-22'}]"),
    ("derived/knowledge.md", "x-jlegal-metadata:", "jlegal:"),
    ("index.md", "](references", "\\](references"),
    ("derived/knowledge.md", "# Boundary", "# Boundary: extra text"),
    ("derived/knowledge.md", "  layer:", "  surplus: 1\n  layer:"),
    ("source", "  layer:", "  surplus: 1\n  layer:"),
    ("source", STAMP, "2026-08-09T00:00:01Z"),
    ("source", "resource: /references", "resource: references"),
    ("source", "resource: jlegal:", "resource: file:"),
    ("source", "status: draft", "status: stable"),
])
def test_resealed_profile_violation(original, tmp_path, file, before, after):
    root = shutil.copytree(original, tmp_path / "submission")
    page = sorted((root / file).glob("*.md"))[0] if file == "source" else root / file
    original_text = page.read_text()
    assert before in original_text
    page.write_text(original_text.replace(before, after, 1))
    reseal(root)
    assert check_okf_format(root) == []
    assert profile_codes(root)
    with pytest.raises(LegalOKFError, match="JLEGAL_OKF_(INDEX|DERIVED|SOURCE_)"):
        validate_okf(root)


@pytest.mark.parametrize("name", ["manifest.json", "index.md", "canonical", "derived/knowledge.md", "source", "pipe"])
def test_no_link_or_special_file_read(original, tmp_path, monkeypatch, name):
    root = shutil.copytree(original, tmp_path / "submission")
    entry = root / name
    if name == "pipe":
        os.mkfifo(entry)
    else:
        entry.rename(tmp_path / "outside")
        entry.symlink_to(tmp_path / "outside")
    monkeypatch.setattr(Path, "read_bytes", lambda *_: pytest.fail("premature file read"))
    with pytest.raises(LegalOKFError, match="JLEGAL_OKF_FILE_SET"):
        validate_okf(root)


EXPORTER_LINE = "by: jlegal-okf-exporter/0.5.0-draft"


def rename_exporter(root, actor):
    pages = [*(root / "source").glob("*.md"), root / "derived/knowledge.md"]
    for page in pages:
        text = page.read_text()
        assert text.count(EXPORTER_LINE) == 1
        page.write_text(text.replace(EXPORTER_LINE, "by: " + actor))
    reseal(root)


def test_suite_accepts_another_exporter_with_its_own_index_prose(original, tmp_path):
    root = shutil.copytree(original, tmp_path / "submission")
    targets = [entry["path"] for entry in json.loads((root / "manifest.json").read_bytes())["files"]
               if entry["path"].startswith(("source/", "derived/", "references/"))]
    text = (root / "index.md").read_text()
    front = text[:text.index("---\n", 4) + 4]
    (root / "index.md").write_text(front + "## Contents\n\nIndependent prose.\n\n" + "".join(
        f"* [Entry {i}](/{name}) - described elsewhere\n" for i, name in enumerate([*targets, "manifest.json"])))
    rename_exporter(root, "independent-exporter/2")
    assert check_okf_format(root) == [] and profile_codes(root) == []
    # The reference validator still accepts only its own deterministic bytes.
    with pytest.raises(LegalOKFError, match="JLEGAL_OKF_INDEX"):
        validate_okf(root)


@pytest.mark.parametrize("actor", ["exporter", "'human:someone'", "'process:nightly'", "/1", "a/", "1", "'a b/1'", "[a/1]", "null"])
def test_exporter_must_be_a_tool_actor(original, tmp_path, actor):
    root = shutil.copytree(original, tmp_path / "submission")
    rename_exporter(root, actor)
    assert profile_codes(root) == ["CONCEPT_METADATA"]


@pytest.mark.parametrize("change", [
    lambda line: "", lambda line: "    " + line, lambda line: "```\n" + line + "\n```", lambda line: "~~~~\n" + line + "\n~~~",
    lambda line: "<!--\n" + line + "\n-->", lambda line: "<div>\n" + line + "\n</div>",
    lambda line: line.replace("[", "\\["), lambda line: line.replace("[", "[`").replace(")", ")`"),
    lambda line: line + "\n- [Outside](../other.md)", lambda line: line + "\n- [Missing](source/absent.md)",
    lambda line: line + "\n- [Remote](https://example.org/)",
    # The only manifest entry is not a link, or names a directory.
    lambda line: "- [文書]一覧](manifest.json)", lambda line: "- [a [b](manifest.json)",
    lambda line: line.replace(".json", ".json/"), lambda line: line.replace(".json", ".json/."),
    lambda line: line.replace("](", "] ("), lambda line: line.replace("[", "[a <b "),
    # A further reference must not escape the check, however it is written.
    lambda line: line + "\n- [追記](missing.md)（補足）", lambda line: line + "\n- [追記](../other.md)有り",
    lambda line: line + " [追記](missing.md)", lambda line: line + "\n  - [追記](missing.md)",
    lambda line: line + "\n1. [追記](missing.md)", lambda line: line + "\n\n[追記](missing.md)",
    lambda line: line + "\n- [追記][x]\n\n[x]: missing.md", lambda line: line + "\n- [追記]\n\n[追記]: missing.md",
    lambda line: line + "\n- [追記](missing.md \"題\")", lambda line: line + "\n- [追記](<missing.md>)",
    lambda line: line + "\n- [追記](missing&#46;md)", lambda line: line + "\n- x\n  ```\n- [追記](missing.md)",
    lambda line: line + "\r- [追記](missing.md)",
    # Autolinks and inline HTML hide a target after a description or in prose.
    lambda line: line + " <1@example.org>", lambda line: line + "\n\nSee <+a@example.org>.",
    lambda line: line + " <_@example.org>", lambda line: line + " <`@example.org>",
    lambda line: line + " See <https://example.org/>.", lambda line: line + "\n\nSee <mailto:a@example.org>.",
    lambda line: line + '（<a href="missing.md">追記</a>）', lambda line: line + "\n- <https://example.org/>",
    lambda line: line + " \\\\<https://example.org/>", lambda line: line + " `a\\`<https://example.org/>",
])
def test_index_must_link_the_bundle_files(original, tmp_path, change):
    root = shutil.copytree(original, tmp_path / "submission")
    page, line = root / "index.md", "- [Generated bundle manifest](manifest.json)"
    text = page.read_text()
    assert text.count(line) == 1
    page.write_text(text.replace(line, change(line)))
    reseal(root)
    assert profile_codes(root) == ["INDEX_LINKS"]


@pytest.mark.parametrize("entry", [
    "- [一覧](manifest.json)（JSON）", "- [一覧](manifest.json) （JSON）", "* [一覧 [JSON] 版](/manifest.json)", "+   [a\\]b](./manifest.json)。",
    "- [[一覧]](manifest.json)", "- [一覧](manifest.json#part)", "- [一覧](manifest%2Ejson)\n- 目次（リンクなし）",
    "- [一覧](manifest.json)\n\n```text\n[例](missing.md)\n```", "- [一覧](manifest.json)\r\n",
    "- [a\\](b\\[c\\<d\\`](manifest.json)", "- [一覧](manifest.json) 1 < 2、\\<b>、https://example.org/",
])
def test_equivalent_index_entries(original, tmp_path, entry):
    root = shutil.copytree(original, tmp_path / "submission")
    page, line = root / "index.md", "- [Generated bundle manifest](manifest.json)"
    raw = page.read_bytes()
    assert raw.count(line.encode()) == 1
    page.write_bytes(raw.replace(line.encode(), entry.encode()))
    reseal(root)
    assert profile_codes(root) == []


def test_email_like_text_is_not_an_autolink():
    assert _listed_targets(r"See \<1@example.org> or 1 <2 and 3 > 2") == set()
    assert _listed_targets("~~~\n<1@example.org>\n~~~") == set()


@pytest.mark.parametrize("body,valid", [
    ("# A\n", True), ("## A\n\n* [a](a.md)\n", True), ("###### A\n", True), ("   ## A\r\n", True), ("A\n===\n", True),
    ("A\n---\n", True), ("```\nx\n```\n## A\n", True), ("", False), ("text\n", False), ("#A\n", False), ("####### A\n", False),
    ("    # A\n", False), ("```\n# A\n```\n", False), ("- a\n---\n", False), ("\n---\n", False),
    ("*Title*\n===\n", True), ("**Title** 1\n---\n", True), ("a\nb\n===\n", True), ("<!-- x -->\n# A\n", True), ("-\nA\n===\n", True),
    ("notice\n~~~\na\n~~~\n---\n", False), ("notice\n***\n---\n", False), ("* a\nb\n---\n", False), ("> a\n---\n", False),
    ("1. a\n===\n", False), ("<!--\n\n# A\n-->\n", False), ("<div>\n# A\n</div>\n", False), ("```\n# A\n~~~\n", False),
    ("text\n\n===\n", False), ("    a\n---\n", False),
    # Unindented text after a non-paragraph block starts outside the item.
    ("- ~~~\nordinary\n  # Heading", True), ("- ~~~\nordinary\n\n  # Heading", True),
    ("- <div>\nordinary\n  ## Heading", True), ("- <!--\nordinary\n   # Heading", True),
    ("- a\n  ~~~\nordinary\n  # Heading", True), ("-     code\nordinary\n  # Heading", True),
    ("- a\n  b\nordinary\n  # Nested", False),
    ("- ~~~\n  code\nordinary\n  # Heading", True), ("- <div>\n  text\nordinary\n  # Heading", True),
    ("- a\n      text\nlazy\n  # Nested", False), ("- a\n  <span>\nlazy\n  # Nested", False),
    ("- ~~~\n  code\n  ~~~\n  text\nlazy\n  # Nested", False),
    # Text inside a list item, whatever its form, names no section.
    ("- one\n  continuation\nlazy continuation\n  # Nested", False),
    ("- one\nlazy\nmore\n\n  # Nested", False),
    ("- one\n2. new list\n  # Section", True),
    ("- one\nlazy\n# Section", True), ("- one\nlazy\n\nSection\n===", True),
    ("- ~~~\n  # a\n- b\n", False), ("- <div>\n  # a\n", False), ("- a\n\n  # b\n", False), ("10. a\n    # b\n", False),
    ("-\ta\n\n  ```\n  # b\n", False), ("- a\n\n  b\nc\n---\n", False),
    ("- a\n# A\n", True), ("- a\n # A\n", True), ("- ~~~\n# A\n", True), ("10. a\n   # A\n", True), ("-\n\n  # A\n", True),
    ("- a\n  ~~~\n\nA\n===\n", True),
])
def test_index_heading_level_is_free(tmp_path, body, valid):
    (tmp_path / "index.md").write_bytes(body.encode())
    assert check_okf_format(tmp_path) == ([] if valid else ["OKF_DOCUMENT"])


def test_bundle_below_a_linked_directory(original, tmp_path, monkeypatch):
    (tmp_path / "real").mkdir()
    shutil.copytree(original, tmp_path / "real/bundle")
    (tmp_path / "link").symlink_to("real")
    assert validate_okf(tmp_path / "link/bundle", verify_source=True)["source_reverified"]
    monkeypatch.chdir(tmp_path / "link")
    assert validate_okf("bundle")["valid"]
    (tmp_path / "alias").symlink_to(tmp_path / "real/bundle")
    (tmp_path / "loop").symlink_to("loop")
    (tmp_path / "file").write_text("x")
    for name in ("alias", "alias/", "loop", "loop/bundle", "file", "absent"):
        with pytest.raises(LegalOKFError, match="^JLEGAL_OKF_BUNDLE_DIR$"):
            validate_okf(f"{tmp_path}/{name}")
    # A link inside the bundle is refused through either spelling.
    (tmp_path / "real/bundle/index.md").rename(tmp_path / "outside")
    (tmp_path / "real/bundle/index.md").symlink_to(tmp_path / "outside")
    for name in ("real", "link"):
        with pytest.raises(LegalOKFError, match="^JLEGAL_OKF_FILE_SET$"):
            validate_okf(tmp_path / name / "bundle")


def test_listed_extra_file_is_rejected(original, tmp_path):
    root = shutil.copytree(original, tmp_path / "submission")
    (root / "extra.txt").write_text("x")
    reseal(root, "extra.txt")
    assert profile_codes(root) == ["PROFILE_FILES"]
    with pytest.raises(LegalOKFError, match="JLEGAL_OKF_FILE_SET"):
        validate_okf(root)


def test_boolean_is_not_an_integer(original, tmp_path):
    root = shutil.copytree(original, tmp_path / "submission")
    page = next(p for p in sorted((root / "source").glob("*.md")) if "\n  ordinal: 1\n" in p.read_text())
    page.write_text(page.read_text().replace("\n  ordinal: 1\n", "\n  ordinal: true\n"))
    reseal(root)
    assert profile_codes(root) == ["CONCEPT_FIELDS"]
    with pytest.raises(LegalOKFError, match="JLEGAL_OKF_SOURCE_FIELDS"):
        validate_okf(root)


@pytest.mark.parametrize("target", ["absent", "vacant", "file", "self"])
def test_export_refuses_a_linked_final_name(original, tmp_path, target):
    corpus = tmp_path / "corpus"
    shutil.copytree(original / "canonical", corpus)
    source = original / "references/source.xml"
    (tmp_path / "vacant").mkdir()
    (tmp_path / "file").write_text("kept")
    (tmp_path / "parent").symlink_to("vacant")
    out = tmp_path / "out"
    out.symlink_to("out" if target == "self" else target)
    before = sorted(tmp_path.rglob("*"))
    for spelling in (out, f"{out}/"):
        with pytest.raises(LegalOKFError, match="JLEGAL_OKF_OUTPUT_EXISTS_REFUSED"):
            export_okf(corpus / "corpus.jsonl", corpus / "manifest.json", spelling, source=source)
    assert sorted(tmp_path.rglob("*")) == before and out.is_symlink()
    # A linked parent is still followed, and the same path then validates.
    result = export_okf(corpus / "corpus.jsonl", corpus / "manifest.json", tmp_path / "parent/new", source=source)
    assert result["bundle"] == str(tmp_path / "vacant/new")
    assert validate_okf(tmp_path / "parent/new", verify_source=True)["source_reverified"]


@pytest.mark.parametrize("name", ["absent/../new", "file/../new", "absent/..", "real/absent/../../new",
                                   "bad-parent/new", "bad-parent/sub/new", "broken/new"])
def test_export_refuses_a_parent_step_that_does_not_exist(original, tmp_path, name):
    canonical, source = original / "canonical", original / "references/source.xml"
    (tmp_path / "bad-parent").symlink_to("missing/..")
    (tmp_path / "broken").symlink_to("missing")
    (tmp_path / "file").write_text("kept")
    (tmp_path / "real/sub").mkdir(parents=True)
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(LegalOKFError, match="JLEGAL_OKF_OUTPUT_PARENT"):
        export_okf(canonical / "corpus.jsonl", canonical / "manifest.json", f"{tmp_path}/{name}", source=source)
    assert sorted(tmp_path.rglob("*")) == before
    # Existing steps and new parents without ".." still work at the same path.
    (tmp_path / "link").symlink_to("real/sub")
    for out in ("real/../new", "link/../new", "a/b/new", "link/fresh/new"):
        export_okf(canonical / "corpus.jsonl", canonical / "manifest.json", f"{tmp_path}/{out}", source=source)
        assert validate_okf(f"{tmp_path}/{out}")["valid"]
    assert (tmp_path / "real/new").is_dir()


@pytest.mark.parametrize("title,label", [
    ("架空]構造検証法", "架空\\]構造検証法"), ("架空[構造", "架空\\[構造"), ("架空](x)構造", "架空\\](x)構造"),
    ("架空\\", "架空\\\\"), ("架空`構造", "架空\\`構造"), ("架空&lt;https://example.org/>構造", "架空\\<https://example.org/>構造"),
    ("架空\n\n構造", "架空&#10;&#10;構造"), ("架空&#13;\n構造", "架空&#13;&#10;構造"), ("架空&amp;#93;構造", "架空\\&#93;構造"),
])
def test_law_title_cannot_break_its_index_entry(tmp_path, title, label):
    text = (CATALOG / CASE["source"]).read_text()
    plain = "<LawTitle>架空構造検証法</LawTitle>"
    assert text.count(plain) == 1
    source, corpus, root = tmp_path / "input.xml", tmp_path / "corpus", tmp_path / "bundle"
    source.write_text(text.replace(plain, f"<LawTitle>{title}</LawTitle>"))
    compile_corpus(source, adapter="egov_xml", mapping={"law_id": CASE["official_law_id"]},
                   corpus_id=CASE["corpus_id"], converted_at=STAMP, out_dir=corpus)
    export_okf(corpus / "corpus.jsonl", corpus / "manifest.json", root, source=source)
    assert validate_okf(root, verify_source=True)["source_reverified"]
    index = (root / "index.md").read_bytes().decode()
    assert f"\n- [{label}](source/" in index
    pages = {f"source/{page.name}" for page in (root / "source").glob("*.md")}
    assert pages <= _listed_targets(split_document(index)[1])
    assert "INDEX_LINKS" not in profile_codes(root)


def test_mapping_quotes_the_exact_derived_body():
    text = (CATALOG.parents[1] / "docs/okf-v0.3-mapping.md").read_text()
    quoted = text.split("````markdown\n", 1)[1].split("````", 1)[0]
    assert quoted == _DERIVED_BODY


@pytest.mark.parametrize("entry", [
    "- [一覧 [追記](missing.md) 版](manifest.json)",  # The inner link wins in CommonMark.
    "- [追記](manifest.json)\n- x\n  ```\n- [追記](missing.md)",  # The fence ends with its list item.
])
def test_nested_link_and_list_fence_cannot_hide_a_target(original, tmp_path, entry):
    root = shutil.copytree(original, tmp_path / "submission")
    page, line = root / "index.md", "- [Generated bundle manifest](manifest.json)\n"
    text = page.read_text()
    assert text.count(line) == 1
    page.write_text(text.replace(line, "") + "\n" + entry + "\n")
    reseal(root)
    assert profile_codes(root) == ["INDEX_LINKS"]
