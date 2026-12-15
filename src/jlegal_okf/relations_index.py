"""Bind extracted relations to a compiled corpus and encode jlegal-relations/v1.

Binding shares the e-Gov adapter's structural walk and uses the compiled
nodes' version identifiers, including their build provenance.  All operations
are pure: they perform no I/O and leave their inputs unchanged.
"""

from __future__ import annotations

import json
import re
from typing import Any, Sequence
from xml.etree.ElementTree import Element

from .egov import _local, _walk_structure
from .errors import JLegalError
from .model import LegalNode, NodeKind, canonical_json, node_identifier
from .relations import Evidence, Path, Scope, _Tree, _children, extract


RELATIONS_SCHEMA = "jlegal-relations/v1"
RULESET = "1-dev"
# Set this to False when the fixed ruleset becomes "1"; result consumers require the key.
RULESET_PROVISIONAL = True


class RelationsError(JLegalError):
    """Relations binding, canonical encoding or document validation failed."""


_ROOT_KEYS = {
    "schema", "ruleset", "source_sha256", "corpus_sha256",
    "definitions", "references", "diagnostics",
}
_NODE_KEYS = {"law_id", "node_id", "version_id", "locator"}
_REFERENCE_RULES = {"R1", "R2", "R3", "X1", "X2", "U1", "U2"}
_REASONS = {
    "NO_TARGET", "AMBIGUOUS_TARGET", "INACTIVE_TARGET",
    "RELATIVE_NOT_CONTIGUOUS", "PASSAGE_UNAVAILABLE", "SCOPE_UNCERTAIN",
    "UNSUPPORTED_FORM", "LAW_TYPE_MISMATCH",
}
_DIAGNOSTIC_REASONS = {"COLUMN_SHAPE", "MIXED_TERM", "EMPTY_TERM"}
_SCOPE_REASONS = {"SCOPE_UNSUPPORTED", "SCOPE_UNAVAILABLE"}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_SHAPE = "JLEGAL_RELATIONS_SHAPE"
_BYTES = "JLEGAL_RELATIONS_BYTES"


def bind_nodes(law: Element, nodes: Sequence[LegalNode]) -> dict[Path, LegalNode]:
    """Map Law-rooted element paths to matching compiled nodes.

    Raise RelationsError if the structure or node identities cannot be bound.
    """
    if not isinstance(law.tag, str) or _local(law.tag) != "Law":
        raise RelationsError("JLEGAL_RELATIONS_BINDING_LAW")
    bodies = [child for child in _children(law) if _local(child.tag) == "LawBody"]
    if len(bodies) != 1 or len({node.law_id for node in nodes}) != 1:
        raise RelationsError("JLEGAL_RELATIONS_BINDING_LAW")

    by_locator: dict[str, LegalNode] = {}
    for node in nodes:
        if node.locator in by_locator:
            raise RelationsError("JLEGAL_RELATIONS_BINDING_DUPLICATE")
        by_locator[node.locator] = node
    root = by_locator.get("/law/root")
    if root is None or root.kind is not NodeKind.LAW or root.parent_id is not None:
        raise RelationsError("JLEGAL_RELATIONS_BINDING_LAW")
    if root.node_id != node_identifier(root.law_id, root.locator):
        raise RelationsError("JLEGAL_RELATIONS_BINDING_IDENTITY")

    tree = _Tree(law)
    bound = {(): root}
    elements: dict[int, LegalNode] = {}
    matched = {root.locator}
    for element, parent, kind, _tag, _path, _ordinal, _branch, locator in _walk_structure(bodies[0], root.law_id):
        if locator in matched:
            raise RelationsError("JLEGAL_RELATIONS_BINDING_DUPLICATE")
        node = by_locator.get(locator)
        if node is None:
            raise RelationsError("JLEGAL_RELATIONS_BINDING_UNMATCHED")
        parent_node = root if parent is None else elements[id(parent)]
        if (
            node.kind is not kind
            or node.node_id != node_identifier(root.law_id, locator)
            or node.parent_id != parent_node.node_id
        ):
            raise RelationsError("JLEGAL_RELATIONS_BINDING_IDENTITY")
        matched.add(locator)
        elements[id(element)] = node
        bound[tree.path[id(element)]] = node
    if matched != set(by_locator):
        raise RelationsError("JLEGAL_RELATIONS_BINDING_UNMATCHED")
    return bound


_bind = bind_nodes


def _node_object(bound: dict[Path, LegalNode], path: Path) -> dict[str, str]:
    node = bound.get(path)
    if node is None:
        raise RelationsError("JLEGAL_RELATIONS_BINDING_UNMATCHED")
    return {
        "law_id": node.law_id,
        "node_id": node.node_id,
        "version_id": node.version_id,
        "locator": node.locator,
    }


def _character_evidence(evidence: Evidence) -> dict[str, Any]:
    return {"path": list(evidence.path), "start": evidence.start, "end": evidence.end}


def _scope_object(bound: dict[Path, LegalNode], scope: Scope) -> dict[str, Any]:
    if scope.kind == "law":
        return {"kind": "law"}
    if scope.kind == "node":
        if scope.path is None:
            raise RelationsError(_SHAPE)
        return {"kind": "node", "target": _node_object(bound, scope.path)}
    if scope.kind == "unresolved":
        return {"kind": "unresolved", "surface": scope.surface, "reason": scope.reason}
    raise RelationsError(_SHAPE)


def build_relations(
    law: Element, nodes: Sequence[LegalNode], *, source_sha256: str, corpus_sha256: str,
) -> dict[str, Any]:
    """Extract and bind relations to nodes compiled from the same source XML."""
    bound = bind_nodes(law, nodes)
    extraction = extract(law)
    definitions = [
        {
            "rule_id": record.rule_id,
            "source": _node_object(bound, record.owner),
            "defined_term": record.term,
            "evidence": _character_evidence(record.evidence),
            "scope": _scope_object(bound, record.scope),
        }
        for record in extraction.definitions
    ]
    references = []
    for record in extraction.references:
        reference = {
            "rule_id": record.rule_id,
            "source": _node_object(bound, record.owner),
            "surface": record.surface,
            "evidence": _character_evidence(record.evidence),
            "status": record.status,
        }
        if record.status == "resolved":
            targets = []
            for target in record.targets or ():
                value: dict[str, Any] = _node_object(bound, target.path)
                if target.passages:
                    value["passages"] = [list(path) for path in target.passages]
                targets.append(value)
            reference["targets"] = targets
        elif record.status == "unresolved":
            reference["reason"] = record.reason
        elif record.status == "external":
            citation = record.citation
            if citation is None:
                raise RelationsError(_SHAPE)
            reference["citation"] = {
                "law_title": citation.law_title,
                "title_start": citation.title_start,
                "title_end": citation.title_end,
                "article": citation.article,
                "branch": list(citation.branch),
            }
            if record.rule_id == "X2":
                reference["citation"]["end_article"] = citation.end_article
                reference["citation"]["end_branch"] = (
                    list(citation.end_branch) if citation.end_branch is not None else None
                )
        references.append(reference)
    document = {
        "schema": RELATIONS_SCHEMA,
        "ruleset": RULESET,
        "source_sha256": source_sha256,
        "corpus_sha256": corpus_sha256,
        "definitions": definitions,
        "references": references,
        "diagnostics": [
            {
                "rule_id": record.rule_id,
                "source": _node_object(bound, record.owner),
                "reason": record.reason,
                "evidence": {"path": list(record.evidence.path)},
            }
            for record in extraction.diagnostics
        ],
    }
    _validate_document(document)
    return document


def relations_bytes(document: dict[str, Any]) -> bytes:
    """Return canonical JSON with exactly one final line feed."""
    return canonical_json(document) + b"\n"


def _keys(value: Any, expected: set[str]) -> None:
    if not isinstance(value, dict) or set(value) != expected:
        raise RelationsError(_SHAPE)


def _string(value: Any) -> None:
    if not isinstance(value, str) or not value:
        raise RelationsError(_SHAPE)


def _choice(value: Any, choices: set[str]) -> None:
    _string(value)
    if value not in choices:
        raise RelationsError(_SHAPE)


def _integer(value: Any, minimum: int = 0, maximum: int | None = None) -> None:
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise RelationsError(_SHAPE)


def _array(value: Any, *, nonempty: bool = False) -> None:
    if not isinstance(value, list) or (nonempty and not value):
        raise RelationsError(_SHAPE)


def _path(value: Any, *, nonempty: bool = True) -> None:
    _array(value, nonempty=nonempty)
    for index in value:
        _integer(index)


def _node(value: Any, *, target: bool = False) -> None:
    has_passages = target and isinstance(value, dict) and "passages" in value
    _keys(value, _NODE_KEYS | {"passages"} if has_passages else _NODE_KEYS)
    for key in _NODE_KEYS:
        _string(value[key])
    if has_passages:
        _array(value["passages"], nonempty=True)
        seen = set()
        for path in value["passages"]:
            _path(path)
            key = tuple(path)
            if key in seen:
                raise RelationsError(_SHAPE)
            seen.add(key)


def _evidence(value: Any, *, structural: bool = False) -> None:
    _keys(value, {"path"} if structural else {"path", "start", "end"})
    # Both kinds point inside the Law element: a Sentence, or a diagnosed Item.
    _path(value["path"])
    if not structural:
        _integer(value["start"])
        _integer(value["end"])
        if value["start"] >= value["end"]:
            raise RelationsError(_SHAPE)


def _definition(value: Any) -> None:
    _keys(value, {"rule_id", "source", "defined_term", "evidence", "scope"})
    _choice(value["rule_id"], {"D1", "D2", "D3", "D4", "D5"})
    _node(value["source"])
    _string(value["defined_term"])
    _evidence(value["evidence"])
    _scope(value["scope"])


def _scope(value: Any) -> None:
    if not isinstance(value, dict):
        raise RelationsError(_SHAPE)
    kind = value.get("kind")
    _choice(kind, {"law", "node", "unresolved"})
    if kind == "law":
        _keys(value, {"kind"})
    elif kind == "node":
        _keys(value, {"kind", "target"})
        _node(value["target"])
    else:
        _keys(value, {"kind", "surface", "reason"})
        _string(value["surface"])
        _choice(value["reason"], _SCOPE_REASONS)


def _citation(value: Any, rule: str, start: int) -> None:
    keys = {"law_title", "title_start", "title_end", "article", "branch"}
    if rule == "X2":
        keys |= {"end_article", "end_branch"}
    _keys(value, keys)
    _string(value["law_title"])
    _integer(value["title_start"])
    _integer(value["title_end"])
    if not value["title_start"] < value["title_end"] <= start:
        raise RelationsError(_SHAPE)
    for prefix in (("", "end_") if rule == "X2" else ("",)):
        _integer(value[prefix + "article"], 1, 9999)
        _array(value[prefix + "branch"])
        for part in value[prefix + "branch"]:
            _integer(part, 1, 9999)


def _reference(value: Any) -> None:
    if not isinstance(value, dict):
        raise RelationsError(_SHAPE)
    status = value.get("status")
    _choice(status, {"resolved", "unresolved", "external"})
    extra = {"resolved": "targets", "unresolved": "reason", "external": "citation"}[status]
    _keys(value, {"rule_id", "source", "surface", "evidence", "status", extra})
    rule = value["rule_id"]
    _choice(rule, _REFERENCE_RULES)
    _node(value["source"])
    _string(value["surface"])
    _evidence(value["evidence"])
    if status == "resolved":
        _choice(rule, {"R1", "R2", "R3"})
        _array(value["targets"], nonempty=True)
        seen = set()
        for target in value["targets"]:
            _node(target, target=True)
            if target["node_id"] in seen:
                raise RelationsError(_SHAPE)
            seen.add(target["node_id"])
    elif status == "unresolved":
        _choice(rule, {"R1", "R2", "R3", "U1", "U2"})
        _choice(value["reason"], _REASONS)
    else:
        _choice(rule, {"X1", "X2"})
        _citation(value["citation"], rule, value["evidence"]["start"])


def _diagnostic(value: Any) -> None:
    _keys(value, {"rule_id", "source", "reason", "evidence"})
    _choice(value["rule_id"], {"D1"})
    _node(value["source"])
    _choice(value["reason"], _DIAGNOSTIC_REASONS)
    _evidence(value["evidence"], structural=True)


def _validate_document(document: Any) -> None:
    _keys(document, _ROOT_KEYS)
    if document["schema"] != RELATIONS_SCHEMA or document["ruleset"] != RULESET:
        raise RelationsError("JLEGAL_RELATIONS_VERSION")
    for field in ("source_sha256", "corpus_sha256"):
        value = document[field]
        if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
            raise RelationsError(_SHAPE)
    for field, validate in (("definitions", _definition), ("references", _reference), ("diagnostics", _diagnostic)):
        records = document[field]
        _array(records)
        previous = None
        for record in records:
            validate(record)
            evidence = record["evidence"]
            if field == "diagnostics":
                key = (tuple(evidence["path"]), record["rule_id"], record["reason"])
            else:
                key = (tuple(evidence["path"]), evidence["start"], evidence["end"], record["rule_id"])
            if previous is not None and key <= previous:
                raise RelationsError(_SHAPE)
            previous = key


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value = {}
    for key, item in pairs:
        if key in value:
            raise RelationsError(_BYTES)
        value[key] = item
    return value


def _invalid_constant(value: str) -> None:
    raise RelationsError(_BYTES)


def parse_relations(raw: bytes) -> dict[str, Any]:
    """Read only canonical UTF-8 JSON satisfying the complete relations schema."""
    if not isinstance(raw, bytes):
        raise RelationsError(_BYTES)
    try:
        document = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant,
        )
        if raw != relations_bytes(document):
            raise RelationsError(_BYTES)
    except (UnicodeError, ValueError, TypeError, RecursionError) as exc:
        raise RelationsError(_BYTES) from exc
    _validate_document(document)
    return document
