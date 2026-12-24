"""Artifact-only, bounded conformance checks independent of the producer.

No adapters, model constructors, pipeline, or reference validator are imported.
The catalog is trusted review material; submissions are untrusted artifacts.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import unicodedata
import uuid
from urllib.parse import quote, unquote, urlsplit

import yaml


PROFILE = "J-LEGAL-OKF/0.6.0-draft"
RELATIONS_RULESET = "1-dev"
NAMESPACE = uuid.UUID("9b7b7100-8305-5e41-b8d4-e541ce517491")
LAYERS = ("okf_format", "profile", "jori_byte_regression")
LIMIT = 16 * 1024 * 1024
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")


def _require(value: bool, code: str) -> None:
    if not value:
        raise ValueError(code)


def _plain_path(path: Path) -> Path:
    path = path.absolute()
    _require(not any(part.is_symlink() for part in (path, *path.parents)), "UNSAFE_PATH")
    return path


def _relative(root: Path, value: object, *, directory: bool = False) -> Path:
    _require(isinstance(value, str) and bool(value), "UNSAFE_PATH")
    relative = PurePosixPath(value)
    _require(not relative.is_absolute() and not PureWindowsPath(value).drive and all(p not in {"", ".", ".."} and ":" not in p for p in value.split("/")) and "\\" not in value and "\x00" not in value, "UNSAFE_PATH")
    path = _plain_path(root / relative)
    _require(path.resolve().is_relative_to(root.resolve()), "UNSAFE_PATH")
    _require(path.is_dir() if directory else path.is_file(), "ARTIFACT_MISSING")
    if not directory:
        _require(stat.S_ISREG(path.stat().st_mode), "UNSAFE_PATH")
    return path


def _bytes(path: Path) -> bytes:
    _plain_path(path)
    _require(stat.S_ISREG(path.stat().st_mode) and path.stat().st_size <= LIMIT, "ARTIFACT_SIZE")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    _require(len(raw) <= LIMIT, "ARTIFACT_SIZE")
    return raw


def _pairs(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        _require(key not in result, "JSON_DUPLICATE_KEY")
        result[key] = value
    return result


def _parse(raw: bytes | str) -> object:
    return json.loads(raw, object_pairs_hook=_pairs, parse_constant=lambda _: _require(False, "JSON_CONSTANT"))


def _json(path: Path) -> dict:
    value = _parse(_bytes(path))
    _require(type(value) is dict, "JSON_OBJECT")
    return value


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _identity(prefix: str, payload: dict) -> str:
    return prefix + str(uuid.uuid5(NAMESPACE, _sha(_canonical(payload))))


def _norm(value: str, lower: bool = False) -> str:
    result = re.sub(r"[\t\n\r\f\v ]+", " ", unicodedata.normalize("NFKC", value).strip())
    return result.lower() if lower else result


def _tree(root: Path) -> dict[str, Path]:
    result = {}
    _plain_path(root)
    for path in root.rglob("*"):
        _plain_path(path)
        if path.is_dir():
            continue
        _require(stat.S_ISREG(path.stat().st_mode), "UNSAFE_PATH")
        result[path.relative_to(root).as_posix()] = path
        _require(len(result) <= 1024, "ARTIFACT_COUNT")
    return result


def local_target(document: str, target: str) -> str | None:
    """Resolve URI references lexically. External targets are never opened."""
    uri = urlsplit(target)
    if uri.scheme or uri.netloc:
        return None
    path = unquote(uri.path, errors="strict")
    if "\\" in path or "\0" in path or path.startswith("//"):
        return None
    if not path:
        return document
    # A final slash or dot segment names a directory, never a regular file.
    directory = path.rsplit("/", 1)[-1] in ("", ".", "..")
    parts = [] if path.startswith("/") else list(PurePosixPath(document).parent.parts)
    for part in path.split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part and part != ".":
            parts.append(part)
    return "/".join(parts) + ("/" if directory and parts else "")


def _instant(value):
    fraction = ""
    if isinstance(value, str):
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            value = date.fromisoformat(value)
        elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:[Zz]|[-+][0-9]{2}:[0-9]{2})", value):
            digits = re.search(r"\.([0-9]+)", value)
            fraction = digits[1].rstrip("0") if digits else ""
            if value[-1] not in "Zz" and (int(value[-5:-3]) > 23 or int(value[-2:]) > 59):
                raise ValueError("INVALID_OFFSET")
            value = re.sub(r"\.[0-9]+", "", value)
            value = datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
    elif isinstance(value, datetime):
        fraction = f"{value.microsecond:06d}".rstrip("0")
    if type(value) is date:
        value = datetime.combine(value, datetime.min.time(), timezone.utc)
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("INVALID_TIME")
    return value.astimezone(timezone.utc).replace(microsecond=0), fraction


def trust_tier(front: dict) -> str:
    """§5.3. Never promote an event with an unusable time or actor."""
    generated = front.get("generated")
    try:
        boundary = _instant(generated.get("at")) if generated not in (None, "", []) else None
    except (ValueError, AttributeError, OverflowError):
        return "unverified"
    events = front.get("verified")
    result = "unverified"
    for event in events if isinstance(events, list) else [events]:
        if not isinstance(event, dict):
            continue
        actor = event.get("by")
        if not isinstance(actor, str) or not re.fullmatch(r"[^\s:/]+[:/]\S+", actor):
            continue
        try:
            at = _instant(event.get("at"))
        except (ValueError, OverflowError):
            continue
        if boundary is None or at >= boundary:
            if actor.startswith("human:"):
                return "human-reviewed"
            result = "machine-confirmed"
    return result


class _Reader(yaml.BaseLoader):
    """Compose plain nodes without YAML 1.1 scalar inference or object loading."""

    def compose_node(self, parent, index):
        event = self.peek_event()
        if isinstance(event, yaml.AliasEvent) or len(self.states) > 128:
            raise ValueError("FRONTMATTER")
        node = super().compose_node(parent, index)
        node.explicit_tag = event.tag
        return node


def _decode_node(node):
    tag = node.explicit_tag
    if tag is not None:
        _require(tag.startswith("tag:yaml.org,2002:"), "FRONTMATTER")
        tag = tag.removeprefix("tag:yaml.org,2002:")
    if isinstance(node, yaml.MappingNode):
        _require(tag in (None, "map"), "FRONTMATTER")
        data = {}
        for key, item in node.value:
            name = _decode_node(key)
            _require(type(name) is str and name not in data, "FRONTMATTER")
            data[name] = _decode_node(item)
        return data
    if isinstance(node, yaml.SequenceNode):
        _require(tag in (None, "seq"), "FRONTMATTER")
        return [_decode_node(item) for item in node.value]
    _require(isinstance(node, yaml.ScalarNode), "FRONTMATTER")
    value = node.value
    if tag == "str" or (tag is None and node.style):
        return value
    if tag in (None, "null") and value in ("", "~", "null", "Null", "NULL"):
        return None
    if tag in (None, "bool") and value in ("true", "True", "TRUE", "false", "False", "FALSE"):
        return value.lower() == "true"
    if tag in (None, "int"):
        if re.fullmatch(r"[-+]?[0-9]+", value):
            return int(value, 10)
        if re.fullmatch(r"0o[0-7]+|0x[0-9a-fA-F]+", value):
            return int(value, 0)
    if tag in (None, "float"):
        if re.fullmatch(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value):
            return float(value)
        if re.fullmatch(r"[-+]?\.(inf|Inf|INF)|\.(nan|NaN|NAN)", value):
            return float(value.replace(".", ""))
    _require(tag is None, "FRONTMATTER")
    return value


def _frontmatter(raw: bytes) -> tuple[dict, str]:
    # Decode independently of the exporter's reader. Split only on LF and
    # CRLF; XML character references can place other line breaks in text.
    lines = raw.decode("utf-8").split("\n")
    _require(lines[0] in ("---", "---\r"), "FRONTMATTER")
    end = next((i for i in range(1, len(lines)) if lines[i] in ("---", "---\r")), None)
    _require(end is not None, "FRONTMATTER")
    node = yaml.compose("\n".join(lines[1:end]), Loader=_Reader)
    _require(isinstance(node, yaml.MappingNode), "FRONTMATTER")
    start = end + 1
    if start < len(lines) - 1 and lines[start] in ("", "\r"):
        start += 1
    return _decode_node(node), "\n".join(lines[start:])


_FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*\Z)|~{3,})")
_LIST_ITEM = re.compile(r" {0,3}(?:[-*+]|([0-9]{1,9})[.)])(?:[ \t]+(\S)|[ \t]*\Z)")
_BREAK = re.compile(r" {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})")
_HTML_TAGS = ("address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|dialog|dir|div|dl|dt"
              "|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|legend|li|link|main"
              "|menu|menuitem|nav|noframes|ol|optgroup|option|p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul")
# CommonMark HTML blocks: opening pattern, then the pattern that ends the block.
_HTML = [(re.compile(r" {0,3}" + start, re.I), re.compile(end, re.I)) for start, end in (
    (r"<(?:script|pre|style|textarea)(?:[ \t>]|\Z)", r"</(?:script|pre|style|textarea)>"),
    (r"<!--", r"-->"), (r"<\?", r"\?>"), (r"<![a-z]", r">"), (r"<!\[CDATA\[", r"\]\]>"),
    (r"</?(?:" + _HTML_TAGS + r")(?:[ \t]|/?>|\Z)", r"\A[ \t]*\Z"),
)]
# Any other complete tag alone on its line; this kind cannot interrupt text.
_HTML_TAG = (re.compile(
    r""" {0,3}<(?:/[a-z][a-z0-9-]*[ \t]*|[a-z][a-z0-9-]*(?:[ \t]+[a-z_:][\w.:-]*"""
    r"""(?:[ \t]*=[ \t]*(?:[^\s"'=<>`]+|'[^']*'|"[^"]*"))?)*[ \t]*/?)>[ \t]*\Z""", re.I), re.compile(r"\A[ \t]*\Z"))


def _lines(text: str) -> list[str]:
    return re.split(r"\r\n|\n|\r", text)


def _closes(line: str, fence: str) -> bool:
    return re.fullmatch(r" {0,3}" + re.escape(fence) + re.escape(fence[0]) + r"*[ \t]*", line) is not None


def _item_block(line: str, continuing: bool) -> tuple[bool, str, re.Pattern | None]:
    """Track the item's active block so only prose can continue without indentation."""
    opened = _FENCE.match(line)
    if opened:
        return False, opened[1], None
    kinds = _HTML if continuing else [*_HTML, _HTML_TAG]
    for start, end in kinds:
        match = start.match(line)
        if match:
            rest = line[match.end():]
            return False, "", None if rest and end.search(rest) else end
    return continuing or not line.startswith("    "), "", None


def _has_heading(text: str) -> bool:
    """§8 asks for a heading above each section, at no particular level.

    Track only the block boundaries that decide whether a line is a heading.
    ``lazy`` means the line may continue a list item, quotation or HTML text,
    where a following underline is not a heading of its own. Text indented to
    a list item's content belongs to that item and names no section.
    """
    fence, html_end, paragraph, lazy, content = "", None, False, False, 0
    empty_item = False
    for line in _lines(text):
        columns = line.expandtabs(4)
        inside_item = content and columns.startswith(" " * content)
        if content and (fence or html_end is not None):
            if inside_item or not line.strip(" \t"):
                line = columns[content:]
            else:
                # An unindented line exits the item and any block it contains.
                content, fence, html_end = 0, "", None
        if fence:
            if _closes(line, fence):
                fence = ""
            continue
        if html_end is not None:
            if html_end.search(line):
                html_end = None
            continue
        if not line.strip(" \t"):
            if empty_item:  # A blank line ends an item that has no text yet.
                content = 0
            paragraph = lazy = empty_item = False
            continue
        empty_item = False
        if inside_item:
            paragraph = False
            lazy, fence, html_end = _item_block(columns[content:], lazy)
            continue
        if re.match(r" {0,3}#{1,6}(?:[ \t]|\Z)", line):
            return True
        if paragraph and re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", line):
            return True
        opened = _FENCE.match(line)
        if opened:
            content = 0
            fence, paragraph, lazy = opened[1], False, False
            continue
        kinds = _HTML if paragraph or lazy else [*_HTML, _HTML_TAG]
        block = next(((start, end) for start, end in kinds if start.match(line)), None)
        if block:
            content = 0
            paragraph = lazy = False
            # A one-line block ends where it starts; the opening is not its end.
            rest = line[block[0].match(line).end():]
            html_end = None if block[1].search(rest) and rest else block[1]
            continue
        if _BREAK.fullmatch(line):
            content = 0
            paragraph = lazy = False
            continue
        item = _LIST_ITEM.match(line)
        # An unindented continuation can still belong to the list paragraph.
        # Preserve its content column until a block interrupts the paragraph.
        if item and not (paragraph and (item[2] is None or item[1] not in (None, "1"))):
            paragraph, empty_item = False, item[2] is None
            marker = re.match(r" *[^ ]+", columns).end()
            text_at = len(columns) - len(columns[marker:].lstrip(" "))
            # Five or more spaces start indented code one space after the marker.
            content = marker + 1 if empty_item or text_at > marker + 4 else text_at
            lazy = False
            if not empty_item:
                lazy, fence, html_end = _item_block(columns[content:], False)
        elif re.match(r" {0,3}>", line):
            content = 0
            paragraph, lazy = False, True
        elif not paragraph and not lazy:
            content = 0
            paragraph = re.match(r" {0,3}[^ \t]", line) is not None
    return False


# Balanced or escaped brackets only: an unmatched "]" ends a CommonMark label.
_PLAIN = r"(?:[^\\\[\]`<]|\\.)"
_LABEL = rf"(?:{_PLAIN}|\[(?:{_PLAIN}|\[{_PLAIN}*\])*\])*"
_ENTRY = re.compile(rf"[-*+] {{1,4}}\[{_LABEL}\]\(([^()<>&\\\s]+)\)(.*)")
_REFERENCE = re.compile(r"\]\(|\]\[|\]:")
_ESCAPE = re.compile(r"\\.")
# An autolink, an HTML tag, a comment or another construct that "<" can open.
_MARKUP = re.compile(r"<(?:[a-z/!?]|[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@)", re.I)


def _listed_targets(listing: str) -> set | None:
    """Destinations of ``- [label](target)`` entries, or None if unreadable.

    This is a bounded grammar, not a Markdown parser. Outside fenced code,
    each inline link, reference link and definition must be such an entry,
    and no autolink or HTML may appear, even in a description.
    Anything else that could be a link makes the listing unreadable instead
    of being skipped, so no destination escapes the check.
    """
    targets, fence = set(), ""
    for line in _lines(listing):
        if fence:
            if _closes(line, fence):
                fence = ""
            continue
        opened = _FENCE.match(line)
        if opened:
            if line[0] == " ":  # It may belong to a list item that ends first.
                return None
            fence = opened[1]
            continue
        entry = _ENTRY.fullmatch(line)
        rest = line
        if entry:
            label = line[:entry.start(1) - 2]
            if _REFERENCE.search(_ESCAPE.sub("x", label)):
                return None
            targets.add(local_target("index.md", entry[1]))
            rest = entry[2]
        if _REFERENCE.search(rest) or re.match(r" {0,3}<", line) or _MARKUP.search(_ESCAPE.sub("x", rest)):
            return None
    return targets


def check_okf_format(bundle: Path) -> list[str]:
    """§11 structural checks, within the suite's safe input limits."""
    errors = set()
    for name, path in sorted(_tree(bundle).items()):
        if not name.endswith(".md") or any(part.startswith(".") for part in name.split("/")):
            continue
        try:
            text = _bytes(path).decode("utf-8")
            has_header = text.startswith(("---\n", "---\r\n")) or text == "---"
            value, body = _frontmatter(text.encode("utf-8")) if has_header else ({}, text)
            if path.name == "index.md":
                _require(not has_header or name == "index.md", "OKF_INDEX")
                _require(_has_heading(body), "OKF_INDEX")
            elif path.name == "log.md":
                _require(not has_header, "OKF_LOG")
                previous = date.max
                for line in body.splitlines():
                    if line.startswith("## "):
                        label = line[3:].strip()
                        current = date.fromisoformat(label)
                        _require(current.isoformat() == label and current <= previous, "OKF_LOG_DATE")
                        previous = current
            elif value.get("type") not in (None, "", []):
                _require(isinstance(value["type"], str), "OKF_TYPE")
        except (ValueError, OverflowError, RecursionError, yaml.YAMLError):
            errors.add("OKF_DOCUMENT")
    return sorted(errors)


def _records(path: Path) -> list[dict]:
    values = [_parse(line) for line in _bytes(path).split(b"\n") if line.strip()]
    _require(all(type(value) is dict for value in values), "RECORD_SHAPE")
    return values


def _source_payload_matches(body: str, node: dict) -> bool:
    """Independently construct the complete DB-DISPLAY-1 body."""
    title = node["heading"] or node["label"] or node["locator"]
    begin = f"<!-- jlegal-source:{node['version_id']}:begin -->"
    end = f"<!-- jlegal-source:{node['version_id']}:end -->"
    return body == "# " + title + "\n\n## Source text\n\n" + begin + node["text"] + end + "\n"


_RELATION_NODE_KEYS = {"law_id", "node_id", "version_id", "locator"}


def _relations_shape(document: object) -> None:
    """Check the relations index contract independently of extraction."""
    def require(condition: bool) -> None:
        _require(condition, "RELATIONS_SHAPE")

    def keys(value: object, expected: set[str]) -> bool:
        return type(value) is dict and set(value) == expected

    def text(value: object) -> bool:
        return type(value) is str and bool(value)

    def index(value: object) -> bool:
        return type(value) is int and value >= 0

    def path(value: object) -> bool:
        return type(value) is list and bool(value) and all(index(i) for i in value)

    def sha256(value: object) -> bool:
        return type(value) is str and SHA.fullmatch(value) is not None

    def node(value: object, *, target: bool = False) -> None:
        if target and type(value) is dict and "passages" in value:
            require(keys(value, _RELATION_NODE_KEYS | {"passages"}))
            passages = value["passages"]
            require(type(passages) is list and bool(passages) and all(path(p) for p in passages))
            require(len({tuple(p) for p in passages}) == len(passages))
        else:
            require(keys(value, _RELATION_NODE_KEYS))
        require(all(text(value[key]) for key in _RELATION_NODE_KEYS))

    def scope(value: object) -> None:
        require(type(value) is dict)
        kind = value.get("kind")
        if kind == "law":
            require(keys(value, {"kind"}))
        elif kind == "node":
            require(keys(value, {"kind", "target"}))
            node(value["target"])
        else:
            require(kind == "unresolved" and keys(value, {"kind", "surface", "reason"}))
            require(text(value["surface"]))
            require(value["reason"] in ("SCOPE_UNSUPPORTED", "SCOPE_UNAVAILABLE"))

    def evidence_key(record: dict, field: str) -> tuple:
        evidence = record["evidence"]
        if field == "diagnostics":
            require(keys(evidence, {"path"}) and path(evidence["path"]))
            return tuple(evidence["path"]), record["rule_id"], record["reason"]
        require(keys(evidence, {"path", "start", "end"}) and path(evidence["path"]))
        start, end = evidence["start"], evidence["end"]
        require(index(start) and index(end) and start < end)
        span = record["defined_term" if field == "definitions" else "surface"]
        require(text(span) and len(span) == end - start)
        return tuple(evidence["path"]), start, end, record["rule_id"]

    def citation(value: object, rule: str, start: int) -> None:
        fields = {"law_title", "title_start", "title_end", "article", "branch"}
        if rule == "X2":
            fields |= {"end_article", "end_branch"}
        require(keys(value, fields))
        title, left, right = value["law_title"], value["title_start"], value["title_end"]
        require(index(left) and index(right) and left < right <= start)
        require(text(title) and len(title) == right - left)

        def article_number(number: object) -> bool:
            return type(number) is int and 1 <= number <= 9999

        for prefix in ("", "end_") if rule == "X2" else ("",):
            branch = value[prefix + "branch"]
            require(article_number(value[prefix + "article"]))
            require(type(branch) is list and all(article_number(part) for part in branch))

    def reference(record: dict, needed: set[str]) -> None:
        status = record.get("status")
        require(status in ("resolved", "unresolved", "external"))
        extra = {"resolved": "targets", "unresolved": "reason", "external": "citation"}[status]
        require(keys(record, needed | {"surface", "status", extra}))
        rule = record["rule_id"]
        if status == "resolved":
            require(rule in ("R1", "R2", "R3"))
            targets = record["targets"]
            require(type(targets) is list and bool(targets))
            for target in targets:
                node(target, target=True)
            require(len({target["node_id"] for target in targets}) == len(targets))
        elif status == "unresolved":
            require(rule in ("R1", "R2", "R3", "U1", "U2"))
            require(record["reason"] in (
                "NO_TARGET", "AMBIGUOUS_TARGET", "INACTIVE_TARGET", "RELATIVE_NOT_CONTIGUOUS",
                "PASSAGE_UNAVAILABLE", "SCOPE_UNCERTAIN", "UNSUPPORTED_FORM", "LAW_TYPE_MISMATCH",
            ))
        else:
            require(rule in ("X1", "X2"))
            citation(record["citation"], rule, record["evidence"]["start"])

    arrays = ("definitions", "references", "diagnostics")
    digests = ("source_sha256", "corpus_sha256")
    require(keys(document, {"schema", "ruleset", *digests, *arrays}))
    require(all(sha256(document[field]) for field in digests))
    common = {"rule_id", "source", "evidence"}
    for field in arrays:
        require(type(document[field]) is list)
        previous = None
        for record in document[field]:
            require(type(record) is dict)
            if field == "definitions":
                require(keys(record, common | {"defined_term", "scope"}) and record["rule_id"] in ("D1", "D2", "D3", "D4", "D5"))
                scope(record["scope"])
            elif field == "diagnostics":
                require(keys(record, common | {"reason"}) and record["rule_id"] == "D1")
                require(record["reason"] in ("COLUMN_SHAPE", "MIXED_TERM", "EMPTY_TERM"))
            else:
                # Evidence and surface must be valid before using the citation's offsets.
                require(common | {"surface"} <= record.keys())
            order = evidence_key(record, field)
            if field == "references":
                reference(record, common)
            node(record["source"])
            require(previous is None or previous < order)
            previous = order


def _check_relations(path: Path | None, nodes: list[dict], source_sha: str, corpus_sha: str) -> list[str]:
    if path is None:
        return ["RELATIONS_MISSING"]
    raw = _bytes(path)
    try:
        document = _parse(raw.decode("utf-8"))
        if raw != _canonical(document) + b"\n":
            return ["RELATIONS_BYTES"]
    except (ValueError, RecursionError):
        return ["RELATIONS_BYTES"]

    versions = {"schema": "jlegal-relations/v1", "ruleset": RELATIONS_RULESET}
    if type(document) is dict and any(document.get(key, value) != value for key, value in versions.items()):
        return ["RELATIONS_VERSION"]
    try:
        _relations_shape(document)
    except ValueError as exc:
        return [str(exc)]

    errors = []
    if document["source_sha256"] != source_sha:
        errors.append("RELATIONS_SOURCE_DIGEST")
    if document["corpus_sha256"] != corpus_sha:
        errors.append("RELATIONS_CORPUS_DIGEST")
    by_id = {node["node_id"]: node for node in nodes}
    law_ids = {node["law_id"] for node in nodes}

    def bound(node: dict) -> bool:
        original = by_id.get(node["node_id"])
        return (
            law_ids == {node["law_id"]} and original is not None
            and all(node[key] == original.get(key) for key in _RELATION_NODE_KEYS)
        )

    for field in ("definitions", "references", "diagnostics"):
        for record in document[field]:
            if not bound(record["source"]) or any(not bound(node) for node in record.get("targets", [])):
                return [*errors, "RELATIONS_BINDING"]
            if field == "definitions" and record["scope"]["kind"] == "node" and not bound(record["scope"]["target"]):
                return [*errors, "RELATIONS_BINDING"]
    return errors


def _profile(bundle: Path, expected: dict, case: dict) -> tuple[list[str], dict[str, dict]]:
    errors = []

    def check(condition: bool, code: str) -> None:
        if not condition:
            errors.append(code)

    files = _tree(bundle)
    relations_path = files.get("derived/relations.json")
    required = {"canonical/corpus.jsonl", "canonical/manifest.json", "canonical/crosswalk.jsonl", "canonical/projection.jsonl", "references/source.xml", "manifest.json"}
    if not required <= files.keys():
        return ["PROFILE_FILES"] + (["RELATIONS_MISSING"] if relations_path is None else []), {}
    nodes = _records(files["canonical/corpus.jsonl"])
    by_locator = {n["locator"]: n for n in nodes}
    check(len(by_locator) == len(nodes) == len(expected["nodes"]), "NODE_SET")
    check(set(by_locator) == {e["locator"] for e in expected["nodes"]}, "NODE_SET")
    check(len({n["node_id"] for n in nodes}) == len(nodes), "NODE_ID_DUPLICATE")
    source_hash = case["source_sha256"]
    corpus_hash = _sha(_bytes(files["canonical/corpus.jsonl"]))
    errors.extend(_check_relations(relations_path, nodes, source_hash, corpus_hash))
    check(_sha(_bytes(files["references/source.xml"])) == source_hash, "SOURCE_BYTES")
    law_id = _identity("law_", {"jurisdiction": _norm(expected["jurisdiction"], True), "authority": _norm(expected["authority"], True), "key_kind": "source_law", "key": expected["source_law_key"]})
    source = {"uri": "jlegal:source:sha256:" + source_hash, "sha256": source_hash, "source_key": case["official_law_id"], "adapter": "egov_xml", "page": None, "byte_start": None, "byte_end": None}
    for fixed in expected["nodes"]:
        node = by_locator.get(fixed["locator"])
        if node is None:
            continue
        check(node.get("schema") == "jori-corpus/v4", "NODE_SCHEMA")
        check(set(node) == {"schema", "jurisdiction", "authority", "law_number_key", "source_law_key", "law_id", "node_id", "version_id", "parent_id", "kind", "locator", "depth", "ordinal", "branch", "heading", "label", "attributes", "text", "temporal", "source"}, "NODE_KEYS")
        for key in ("jurisdiction", "authority", "law_number_key", "source_law_key", "temporal"):
            check(_canonical(node.get(key)) == _canonical(expected[key]), "NODE_" + key.upper())
        for key in ("kind", "depth", "ordinal", "branch", "heading", "label"):
            check(_canonical(node.get(key)) == _canonical(fixed[key]), "NODE_" + key.upper())
        check(node.get("text") == fixed["text"], "NODE_TEXT")
        attributes = node["attributes"]
        check(type(attributes) is dict and all(attributes.get(k) == v for k, v in fixed["attributes"].items()), "NODE_ATTRIBUTES")
        extras = {k: v for k, v in attributes.items() if k not in fixed["attributes"] and k != "build_provenance_sha256"}
        check(all(fixed.get("allowed_extra_attributes", {}).get(k) == v for k, v in extras.items()), "NODE_ATTRIBUTES")
        check(all(isinstance(k, str) and isinstance(v, str) for k, v in attributes.items()), "NODE_ATTRIBUTES")
        if "build_provenance_sha256" in attributes:
            check(isinstance(attributes["build_provenance_sha256"], str) and SHA.fullmatch(attributes["build_provenance_sha256"]) is not None, "BUILD_DIGEST")
        node_id = _identity("node_", {"law_id": law_id, "locator": fixed["locator"]})
        parent = fixed["parent_locator"]
        parent_id = _identity("node_", {"law_id": law_id, "locator": parent}) if parent else None
        check(node["law_id"] == law_id and node["node_id"] == node_id and node["parent_id"] == parent_id, "NODE_IDENTITY")
        version = _identity("ver_", {"node_id": node_id, "temporal": node["temporal"], "text": node["text"], "heading": node["heading"], "label": node["label"], "attributes": sorted(attributes.items())})
        check(node["version_id"] == version, "VERSION_IDENTITY")
        check(node["source"] == source, "SOURCE_IDENTITY")

    projections = _records(files["canonical/projection.jsonl"])
    projection_keys = {"schema", "projection_id", "projection_version", "node_id", "version_id", "law_id", "locator", "heading", "text", "kind", "temporal", "evidence"}
    projected = {}
    projection_ids = set()
    for p in projections:
        valid_fields = (all(type(p.get(k)) is str and bool(p[k]) for k in ("projection_id", "projection_version", "node_id", "version_id", "law_id", "locator"))
                        and (p.get("heading") is None or type(p["heading"]) is str)
                        and all(type(p.get(k)) is str for k in ("text", "kind"))
                        and all(type(p.get(k)) is dict for k in ("temporal", "evidence")))
        check(p.get("schema") == "jori-projection/v1" and set(p) == projection_keys and valid_fields, "PROJECTION_SCHEMA")
        if not valid_fields:
            # Do not hash, concatenate or use malformed values as mapping keys.
            continue
        check(p["projection_version"] == "1", "PROJECTION_VERSION")
        identity = "projection_" + _sha((p["version_id"] + "|full-node-v1|" + p["text"]).encode("utf-8"))[:32]
        check(p["projection_id"] == identity, "PROJECTION_IDENTITY")
        check(p["projection_id"] not in projection_ids, "PROJECTION_ID_DUPLICATE")
        projection_ids.add(p["projection_id"])
        key = (p["node_id"], p["version_id"])
        check(key not in projected, "PROJECTION_SET")
        projected[key] = p
    substantive = {(n["node_id"], n["version_id"]): n for n in nodes if n["kind"] != "law"}
    check(len(projected) == len(projections) and set(projected) == set(substantive), "PROJECTION_SET")
    for key in set(projected) & set(substantive):
        check(all(projected[key].get(k) == substantive[key][k] for k in ("node_id", "version_id", "law_id", "locator", "heading", "text", "kind", "temporal")), "PROJECTION_CONTENT")
        check(projected[key].get("evidence") == source, "PROJECTION_SOURCE")
    check(_bytes(files["canonical/crosswalk.jsonl"]) == b"", "CROSSWALK_UNEXPECTED")
    crosswalk = _records(files["canonical/crosswalk.jsonl"])

    manifest = _json(files["canonical/manifest.json"])
    # These fixed recipes assert no rights. A rights-bearing case requires a
    # separately reviewed v6 recipe; accepting its name alone is insufficient.
    manifest_keys = {"schema", "corpus_id", "node_count", "law_count", "crosswalk_count", "projection_count", "hierarchy_status", "canonicalization", "adapter", "adapter_version", "inputs", "required_input_roles", "build_recipe", "corpus_sha256", "crosswalk_sha256", "projection_sha256", "build_options_sha256", "acquisition", "conversion", "converted_at"}
    check(manifest.get("schema") == "jori-manifest/v5" and set(manifest) == manifest_keys, "MANIFEST_SCHEMA")
    check(all(type(manifest.get(k)) is int and manifest[k] >= 0 for k in ("node_count", "law_count", "crosswalk_count", "projection_count"))
          and all(type(manifest.get(k)) is str and bool(manifest[k]) for k in ("corpus_id", "hierarchy_status", "canonicalization", "adapter", "adapter_version", "converted_at"))
          and all(type(manifest.get(k)) is list for k in ("inputs", "required_input_roles"))
          and all(type(manifest.get(k)) is dict for k in ("build_recipe", "acquisition", "conversion")), "MANIFEST_TYPES")
    check(manifest.get("adapter") == "egov_xml", "MANIFEST_ADAPTER")
    check(type(manifest.get("adapter_version")) is str and manifest["adapter_version"] == "3", "ADAPTER_METADATA")
    check(manifest.get("converted_at") == case["converted_at"], "CONVERSION_TIME")
    check(manifest.get("corpus_id") == case["corpus_id"], "CORPUS_ID")
    # Count submitted records independently; the fixed-case empty-crosswalk
    # requirement above remains separate from the count equality predicate.
    actual_counts = {
        "node_count": len(nodes),
        "law_count": len({node["law_id"] for node in nodes}),
        "crosswalk_count": len(crosswalk),
        "projection_count": len(projections),
    }
    check(all(manifest.get(name) == count for name, count in actual_counts.items()), "MANIFEST_COUNTS")
    conversion = manifest.get("conversion", {})
    check(type(conversion) is dict and conversion.get("profile") == PROFILE and all(isinstance(conversion.get(k), str) and conversion[k] for k in ("name", "version")), "CONVERTER_METADATA")
    inputs = manifest.get("inputs", [])
    check([v for v in inputs if v.get("role") == "source"] == [{"role": "source", "uri": source["uri"], "sha256": source_hash}], "MANIFEST_SOURCE")
    recipe = manifest.get("build_recipe", {})
    check(recipe == {"adapter": "egov_xml", "mapping": {"law_id": case["official_law_id"]}}, "BUILD_RECIPE")
    options = {k: manifest[k] for k in ("adapter", "adapter_version", "canonicalization", "hierarchy_status", "inputs", "required_input_roles", "build_recipe", "acquisition", "conversion")}
    if "rights" in manifest:
        options["rights"] = manifest["rights"]
    check(manifest.get("build_options_sha256") == _sha(_canonical(options)), "BUILD_OPTIONS_DIGEST")
    fingerprint = _sha(_canonical({"build_recipe": recipe, "inputs": sorted(inputs, key=lambda item: (item["role"], item["uri"], item["sha256"]))}))
    check(all(n["attributes"].get("build_provenance_sha256") == fingerprint for n in nodes), "BUILD_PROVENANCE")
    acquisition = manifest.get("acquisition", {})
    check(acquisition.get("official_law_id") == case["official_law_id"] and acquisition.get("sha256") == source_hash, "ACQUISITION_IDENTITY")
    check(acquisition.get("source_url") is None and acquisition.get("retrieved_at") is None, "ACQUISITION_INVENTED")
    for stem in ("corpus", "crosswalk", "projection"):
        actual = corpus_hash if stem == "corpus" else _sha(_bytes(files["canonical/" + stem + ".jsonl"]))
        check(manifest.get(stem + "_sha256") == actual, "CANONICAL_DIGEST")

    bm = _json(files["manifest.json"])
    check(bm.get("profile") == PROFILE and bm.get("schema") == "jlegal-okf-bundle/v4" and "rights" not in bm, "BUNDLE_SCHEMA")
    entries = bm.get("files", [])
    check(len({v["path"] for v in entries}) == len(entries) and {v["path"] for v in entries} == set(files) - {"manifest.json"}, "BUNDLE_FILE_SET")
    for entry in entries:
        if entry["path"] == "derived/relations.json" and relations_path is None:
            continue
        path = _relative(bundle, entry["path"])
        check(entry["sha256"] == _sha(_bytes(path)), "BUNDLE_SOURCE_DIGEST" if entry["path"] == "references/source.xml" else "BUNDLE_DIGEST")
    check(bm.get("canonical_corpus_sha256") == corpus_hash and bm.get("canonical_manifest_sha256") == _sha(_bytes(files["canonical/manifest.json"])), "BUNDLE_CANONICAL_DIGEST")
    pages = {"source/" + node["version_id"] + ".md" for node in nodes}
    check(set(files) - {"derived/relations.json"} == required | pages | {"index.md", "derived/knowledge.md"},
          "PROFILE_FILES")
    index, listing = _frontmatter(_bytes(files["index.md"]))
    check(index == {
        "okf_version": "0.3",
        "title": "J-LEGAL-OKF Legal Knowledge Bundle",
        "description": "A source-preserving Japanese national-law bundle for provision lookup and source verification.",
    }, "INDEX_METADATA")
    # Headings, labels and descriptions belong to the producer. Only the
    # entries' destinations are fixed, and they must stay inside the bundle.
    targets = pages | {"derived/knowledge.md", "derived/relations.json", "references/source.xml", "manifest.json"}
    destinations = _listed_targets(listing)
    check(destinations is not None and targets <= destinations <= set(files) | targets, "INDEX_LINKS")
    concepts = {}
    derived = []
    for name, path in files.items():
        if not name.endswith(".md") or path.name in {"index.md", "log.md"}:
            continue
        front, body = _frontmatter(_bytes(path))
        extension = front.get("x-jlegal-metadata", {})
        generated = front.get("generated")
        check(type(generated) is dict and set(generated) == {"by", "at"}
              and generated["at"] == case["converted_at"] and isinstance(generated["by"], str)
              and re.fullmatch(r"[^\s:/]+/\S+", generated["by"]) is not None, "CONCEPT_METADATA")
        check(set(front) == {"type", "title", "description", "resource", "sources", "generated",
                             "verified", "status", "x-jlegal-metadata"}
              and isinstance(front.get("type"), str) and bool(front["type"].strip())
              and front.get("verified") == [] and trust_tier(front) == "unverified"
              and front.get("status") == "draft", "CONCEPT_METADATA")
        check(front.get("sources") == [
            {"id": "canonical-corpus", "resource": "/canonical/corpus.jsonl", "title": "Canonical JORI corpus"},
            {"id": "official-source", "resource": "/references/source.xml", "title": "Immutable source XML reference"},
        ] and all(local_target(name, ref["resource"]) in files for ref in front["sources"]), "CONCEPT_SOURCES")
        check(extension.get("profile") == PROFILE and extension.get("converted_at") == case["converted_at"]
              and extension.get("conversion") == conversion and extension.get("acquisition") == acquisition,
              "CONCEPT_PROVENANCE")
        common = {"profile", "layer", "acquisition", "conversion", "converted_at"}
        if extension.get("layer") == "source":
            check(set(extension) == common | {"law_id", "node_id", "version_id", "parent_id", "kind",
                  "locator", "ordinal", "branch", "content_sha256", "source", "temporal", "attributes"},
                  "CONCEPT_FIELDS")
            check(name == "source/" + extension["version_id"] + ".md", "CONCEPT_PATH")
            key = extension["node_id"]
            check(key not in concepts, "CONCEPT_DUPLICATE")
            concepts[key] = (extension, body, front)
        elif extension.get("layer") == "derived":
            check(name == "derived/knowledge.md", "CONCEPT_PATH")
            check(set(extension) == common | {"source_version_ids", "content_policy"}, "CONCEPT_FIELDS")
            check(body == "# Boundary\n\nThis bundle contains no model-generated legal interpretation, "
                  "summary, or advice.\n\nThe relations index `derived/relations.json` lists definitions and "
                  "references found by fixed extraction rules in the embedded source XML. Each record names "
                  "canonical nodes and a position in the source XML. It is not legal interpretation.\n",
                  "DERIVED_BOUNDARY")
            check(front.get("type") == "AI-derived Legal Knowledge"
                  and front.get("resource") == "jlegal://derived/" + quote(law_id, safe="")
                  and front.get("title") == "Derived legal knowledge boundary"
                  and front.get("description") == "No AI-derived legal knowledge is included in this source-preserving export.",
                  "CONCEPT_FIELDS")
            derived.append(extension)
    check(set(concepts) == {n["node_id"] for n in nodes}, "CONCEPT_SET")
    for node in nodes:
        if node["node_id"] not in concepts:
            continue
        ext, body, front = concepts[node["node_id"]]
        kind = node["kind"]
        page_type = ("Japanese Legal Document" if kind == "law" else "Japanese Legal Appendix"
                     if kind in {"appendix", "table", "row", "cell"} else "Japanese Legal Provision")
        key = quote(node["source"]["source_key"] or node["law_id"], safe="")
        check(front.get("type") == page_type
              and front.get("resource") == f"jlegal://law/{key}/{node['node_id']}"
              and front.get("title") == (node["heading"] or node["label"] or f"{kind}: {node['locator']}")
              and front.get("description") == f"Source-preserving {kind} from Japanese legal XML.",
              "CONCEPT_FIELDS")
        check(all(k in ext and _canonical(ext[k]) == _canonical(node[k]) for k in ("law_id", "node_id", "version_id", "parent_id", "kind", "locator", "ordinal", "branch", "source", "temporal", "attributes")), "CONCEPT_FIELDS")
        check(ext.get("content_sha256") == _sha(node["text"].encode()), "CONCEPT_TEXT")
        check(_source_payload_matches(body, node), "SOURCE_DISPLAY_CONTRACT")
        check(ext.get("conversion") == conversion and ext.get("converted_at") == case["converted_at"] and ext.get("acquisition") == acquisition and ext.get("profile") == PROFILE, "CONCEPT_PROVENANCE")
    check(len(derived) == 1 and derived[0].get("content_policy") == "none-generated" and derived[0].get("source_version_ids") == [], "DERIVED_BOUNDARY")
    return sorted(set(errors)), by_locator


def _catalog(path: Path) -> tuple[dict, dict[str, dict]]:
    catalog = _json(_plain_path(path))
    _require(catalog.get("schema") == "jlegal-conformance-catalog/v1", "CATALOG_SCHEMA")
    cases = catalog.get("cases")
    _require(type(cases) is list and bool(cases), "CATALOG_CASES")
    by_id = {}
    for case in cases:
        _require(type(case) is dict and isinstance(case.get("id"), str) and ID.fullmatch(case["id"]) is not None and case["id"] not in by_id, "CATALOG_CASE_ID")
        _require(case.get("method") in {"artifact", "source_tamper", "rejection"}, "CATALOG_METHOD")
        _require(SHA.fullmatch(case.get("source_sha256", "")) is not None, "CATALOG_SOURCE")
        _require(_sha(_bytes(_relative(path.parent, case["source"]))) == case["source_sha256"], "CATALOG_SOURCE_CHANGED")
        if case["method"] != "rejection":
            oracle = _relative(path.parent, case["expected"])
            _require(_sha(_bytes(oracle)) == case["expected_sha256"], "CATALOG_EXPECTED_CHANGED")
        by_id[case["id"]] = case
    requirements = _json(_relative(path.parent, catalog["requirements"]))
    _require(requirements.get("schema") == "jlegal-conformance-requirements/v1", "REQUIREMENTS_SCHEMA")
    for requirement in requirements["requirements"]:
        _require(requirement["layer"] in LAYERS and set(requirement["cases"]) <= by_id.keys() and bool(requirement["spec_anchor"]), "REQUIREMENT_LINK")
    for relation in catalog.get("relations", []):
        _require(relation["method"] in {"same_node_ids", "same_versions", "identical_bundle"} and relation["left"] in by_id and relation["right"] in by_id, "CATALOG_RELATION")
    return catalog, by_id


def check_submission(catalog: Path, submission: Path, out_dir: Path) -> dict:
    """Read a trusted fixed catalog and a case-to-artifact submission; write reports.

    Invalid configuration raises ValueError. Artifact nonconformance returns
    passed=False. No submitted program is invoked and no source is converted.
    """
    catalog, submission, out_dir = Path(catalog), Path(submission), Path(out_dir)
    spec, cases = _catalog(catalog)
    data = _json(_plain_path(submission))
    _require(data.get("schema") == "jlegal-conformance-submission/v1" and type(data.get("cases")) is list, "SUBMISSION_SCHEMA")
    _require(type(data.get("jori_byte_regression", False)) is bool, "SUBMISSION_REGRESSION")
    _plain_path(out_dir)
    _require(not out_dir.exists(), "OUTPUT_EXISTS")
    submissions = {}
    global_errors = []
    for entry in data["cases"]:
        _require(type(entry) is dict and isinstance(entry.get("id"), str), "SUBMISSION_CASE")
        if entry["id"] not in cases:
            global_errors.append("UNKNOWN_CASE")
        elif entry["id"] in submissions:
            global_errors.append("DUPLICATE_CASE")
        else:
            submissions[entry["id"]] = entry
    rows = []
    artifacts = {}
    for key, case in cases.items():
        errors = []
        okf_errors = []
        byte_errors = []
        okf_checked = False
        byte_checked = False
        entry = submissions.get(key)
        if entry is None:
            errors.append("MISSING_CASE")
        else:
            try:
                source = _relative(submission.parent, entry["source"])
                _require(_sha(_bytes(source)) == case["source_sha256"] and entry.get("source_sha256") == case["source_sha256"] and entry.get("official_law_id") == case["official_law_id"], "SUBMISSION_SOURCE")
                if case["method"] == "rejection":
                    _require(entry.get("outcome") == "rejected", "REJECTION_EXPECTED")
                    receipt = _json(_relative(submission.parent, entry["rejection"]))
                    _require(receipt.get("accepted") is False and receipt.get("code") == case["diagnostic"] and receipt.get("source_sha256") == case["source_sha256"] and receipt.get("official_law_id") == case["official_law_id"], "REJECTION_RECORD")
                else:
                    _require(entry.get("outcome") == "artifacts", "ARTIFACTS_EXPECTED")
                    bundle = _relative(submission.parent, entry["bundle"], directory=True)
                    expected = _json(_relative(catalog.parent, case["expected"]))
                    okf_errors = check_okf_format(bundle)
                    okf_checked = True
                    profile_errors, nodes = _profile(bundle, expected, case)
                    if case["method"] == "source_tamper":
                        _require("SOURCE_BYTES" in profile_errors, "TAMPER_NOT_DEMONSTRATED")
                        errors.extend(e for e in profile_errors if e not in {"SOURCE_BYTES", "BUNDLE_SOURCE_DIGEST"})
                    else:
                        errors.extend(profile_errors)
                        artifacts[key] = (bundle, nodes)
                    if data.get("jori_byte_regression") and "jori_sha256" in case:
                        byte_checked = True
                        for name, digest in case["jori_sha256"].items():
                            if _sha(_bytes(_relative(bundle, name))) != digest:
                                byte_errors.append("JORI_BYTES")
            except (ValueError, OverflowError, RecursionError, yaml.YAMLError, KeyError, TypeError, AttributeError, OSError):
                errors.append("ARTIFACT_INVALID")
        rows.append({"id": key, "layers": {"okf_format": {"status": "fail" if okf_errors else ("pass" if okf_checked else "not_checked"), "codes": okf_errors}, "profile": {"status": "fail" if errors else "pass", "codes": sorted(set(errors))}, "jori_byte_regression": {"status": "fail" if byte_errors else ("pass" if byte_checked else "not_checked"), "codes": sorted(set(byte_errors))}}})
    relations = []
    for relation in spec.get("relations", []):
        left = artifacts.get(relation["left"])
        right = artifacts.get(relation["right"])
        passed = False
        if left and right:
            if relation["method"] == "identical_bundle":
                a, b = _tree(left[0]), _tree(right[0])
                passed = set(a) == set(b) and all(_bytes(a[k]) == _bytes(b[k]) for k in a)
            else:
                field = "node_id" if relation["method"] == "same_node_ids" else "version_id"
                shared = set(left[1]) & set(right[1])
                passed = bool(shared) and all(left[1][k][field] == right[1][k][field] for k in shared)
        relations.append({"id": relation["id"], "status": "pass" if passed else "fail"})
    common_passed = not global_errors and all(r["layers"][layer]["status"] != "fail" for r in rows for layer in ("okf_format", "profile")) and all(r["status"] == "pass" for r in relations)
    result = {"schema": "jlegal-conformance-result/v1", "catalog_sha256": _sha(_bytes(catalog)), "submission_sha256": _sha(_bytes(submission)), "scope": "fixed-case-artifact-conformance", "common_passed": common_passed, "passed": common_passed and all(r["layers"]["jori_byte_regression"]["status"] != "fail" for r in rows), "cases": rows, "relations": relations, "errors": sorted(set(global_errors)), "required_case_count": len(cases), "submitted_known_case_count": len(submissions)}
    out_dir.mkdir(parents=True, exist_ok=False)
    (out_dir / "conformance.json").write_bytes(_canonical(result) + b"\n")
    lines = ["# Fixed-case conformance", "", f"Common checks passed: {str(common_passed).lower()}", "", "| Case | OKF format | Profile | JORI bytes |", "| --- | --- | --- | --- |"]
    lines.extend("| " + r["id"] + " | " + " | ".join(r["layers"][layer]["status"] for layer in LAYERS) + " |" for r in rows)
    lines.extend(["", "Failure codes:"])
    lines.extend("- " + r["id"] + ": " + ", ".join(r["layers"][layer]["codes"]) for r in rows for layer in LAYERS if r["layers"][layer]["codes"])
    lines.extend("- submission: " + code for code in result["errors"])
    lines.extend("- relation: " + r["id"] for r in relations if r["status"] == "fail")
    lines.extend(["", "This checks submitted artifacts for fixed cases; it does not attest producer execution or arbitrary-input conformance.", ""])
    (out_dir / "conformance.md").write_text("\n".join(lines), encoding="utf-8")
    return result
