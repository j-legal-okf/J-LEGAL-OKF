"""Deterministic J-LEGAL-OKF projection and offline verifier.

The generated legal bundle is deliberately separate from the repository's own
``okf/`` project-knowledge bundle.  It projects a verified ``jori-corpus/v4``
artifact into an OKF v0.3 bundle without changing canonical
source text or introducing AI-derived legal assertions.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import stat
import tempfile
from typing import Any
from urllib.parse import quote

import yaml

from .egov import EgovAdmission, MAX_EGOV_XML_BYTES, admit_egov_xml_bytes
from .errors import AdapterError, JLegalError
from .input_limits import read_xml_bytes
from .model import LegalNode, NodeKind, canonical_json, text_sha256
from .okf_format import CoreDumper, split_document
from .pipeline import JLEGAL_CONVERTER, JLEGAL_PROFILE, _MANIFEST_SCHEMA, _MANIFEST_SCHEMA_RIGHTS, _atomic_bytes, _recorded_rights, read_crosswalk, read_jsonl, verify_manifest
from .relations_index import RULESET, RULESET_PROVISIONAL, RelationsError, build_relations, parse_relations, relations_bytes
from .validation import validate_corpus


PROFILE = JLEGAL_PROFILE
BUNDLE_SCHEMA = "jlegal-okf-bundle/v4"
EXPORTER = "jlegal-okf-exporter/0.5.0-draft"
_MANIFEST = "manifest.json"
_SOURCE_STANDARD_FIELDS = {"type", "title", "description", "resource", "sources", "generated", "verified", "status", "x-jlegal-metadata"}
_SOURCE_JLEGAL_FIELDS = {"profile", "layer", "law_id", "node_id", "version_id", "parent_id", "kind", "locator", "ordinal", "branch", "content_sha256", "source", "temporal", "attributes", "acquisition", "conversion", "converted_at"}
_DERIVED_BODY = (
    "# Boundary\n\nThis bundle contains no model-generated legal interpretation, summary, or advice.\n\n"
    "The relations index `derived/relations.json` lists definitions and references found by fixed extraction rules in the embedded source XML. Each record names canonical nodes and a position in the source XML. It is not legal interpretation.\n"
)


class LegalOKFError(JLegalError):
    """A deterministic J-LEGAL-OKF export or validation error."""


def _require_egov_profile_corpus(manifest: dict[str, Any], nodes: list[LegalNode]) -> None:
    """Keep this public profile scoped to its declared e-Gov XML input only."""
    if manifest.get("adapter") != "egov_xml":
        raise LegalOKFError("JLEGAL_OKF_ADAPTER")
    if not nodes or any(node.source.adapter != "egov_xml" for node in nodes):
        raise LegalOKFError("JLEGAL_OKF_SOURCE_ADAPTER")
    if manifest.get("schema") not in {_MANIFEST_SCHEMA, _MANIFEST_SCHEMA_RIGHTS} or not isinstance(manifest.get("acquisition"), dict) or manifest.get("conversion") != JLEGAL_CONVERTER or not isinstance(manifest.get("converted_at"), str):
        raise LegalOKFError("JLEGAL_OKF_ACQUISITION")


def _yaml(value: dict[str, Any]) -> str:
    return yaml.dump(value, Dumper=CoreDumper, allow_unicode=True, default_flow_style=False,
                     sort_keys=False, width=1_000_000).removesuffix("...\n")


def _concept(frontmatter: dict[str, Any], body: str) -> bytes:
    return ("---\n" + _yaml(frontmatter) + "---\n\n" + body).encode("utf-8")


def _parse_concept(path: Path) -> tuple[dict[str, Any], str]:
    try:
        return split_document(path.read_bytes().decode("utf-8"))
    except OSError as exc:
        raise LegalOKFError(f"JLEGAL_OKF_CONCEPT_READ:{path}") from exc
    except (yaml.YAMLError, ValueError, OverflowError, RecursionError) as exc:
        raise LegalOKFError(f"JLEGAL_OKF_FRONTMATTER:{path}") from exc


def _same_fields(actual: dict, expected: dict) -> bool:
    # Ordinary Python equality considers true and 1 equal.
    try:
        return canonical_json(actual) == canonical_json(expected)
    except (TypeError, ValueError):
        return False


def _json(path: Path, code: str) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise LegalOKFError(code) from exc
    if type(value) is not dict or raw != canonical_json(value) + b"\n":
        raise LegalOKFError(code)
    return value


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _type_for(node: LegalNode) -> str:
    if node.kind is NodeKind.LAW:
        return "Japanese Legal Document"
    if node.kind in {NodeKind.APPENDIX, NodeKind.TABLE, NodeKind.ROW, NodeKind.CELL}:
        return "Japanese Legal Appendix"
    return "Japanese Legal Provision"


def _read_bundle_source(path: Path) -> bytes:
    """Reject links and oversized files before reading one bounded snapshot."""
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise LegalOKFError("JLEGAL_OKF_SOURCE_UNAVAILABLE") from exc
    if not stat.S_ISREG(metadata.st_mode):
        raise LegalOKFError("JLEGAL_OKF_SOURCE_UNAVAILABLE")
    if metadata.st_size > MAX_EGOV_XML_BYTES:
        raise LegalOKFError("JLEGAL_OKF_SOURCE_TOO_LARGE")
    try:
        return read_xml_bytes(path, max_bytes=MAX_EGOV_XML_BYTES,
                              diagnostic_prefix="JLEGAL_OKF_SOURCE")
    except AdapterError as exc:
        code = "JLEGAL_OKF_SOURCE_TOO_LARGE" if str(exc) == "JLEGAL_OKF_SOURCE_TOO_LARGE" else "JLEGAL_OKF_SOURCE_UNAVAILABLE"
        raise LegalOKFError(code) from exc


def _source_law_id(manifest: dict[str, Any]) -> str | None:
    """Use the verified recipe's identifier exactly as the e-Gov adapter does."""
    mapping = manifest["build_recipe"]["mapping"]
    if mapping is not None and (type(mapping) is not dict or set(mapping) != {"law_id"} or not isinstance(mapping.get("law_id"), str) or not mapping["law_id"].strip()):
        raise AdapterError("EGOV_XML_MAPPING")
    return mapping["law_id"] if mapping else None


def _admit_source(raw: bytes, manifest: dict[str, Any]) -> EgovAdmission:
    try:
        return admit_egov_xml_bytes(raw, law_id=_source_law_id(manifest))
    except JLegalError as exc:
        raise LegalOKFError("JLEGAL_OKF_SOURCE_ADMISSION") from exc


def _build_relations(admission: EgovAdmission, nodes: list[LegalNode], corpus_sha: str) -> dict[str, Any]:
    try:
        return build_relations(admission.law, nodes, source_sha256=admission.source_sha256,
                               corpus_sha256=corpus_sha)
    except RelationsError as exc:
        raise LegalOKFError("JLEGAL_OKF_RELATIONS_BINDING") from exc


def _relation_counts(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "ruleset": RULESET,
        "ruleset_provisional": RULESET_PROVISIONAL,
        "definitions": len(doc["definitions"]),
        **{status: sum(reference["status"] == status for reference in doc["references"])
           for status in ("resolved", "external", "unresolved")},
    }


def _source_reference(stage: Path, source: str | Path | None, manifest: dict[str, Any]) -> tuple[str, EgovAdmission]:
    """Embed the immutable source snapshot for a single-source corpus.

    Whether this is a single-source corpus is decided from the verified
    manifest's declared ``role == "source"`` inputs, never from node-level
    fields. A node's ``source`` tuple (including ``source_key``, which is
    outside ``version_id``'s payload) cannot change this decision.

    Role uniqueness is already enforced elsewhere, so a validated manifest
    always declares exactly one ``source`` input; this always takes the
    embed branch. ``node.source.uri`` is a content-addressed logical
    identifier (``jlegal:source:sha256:<hex>``), never a resolvable path, so
    it cannot be used to find the file; the caller must supply it
    explicitly. Relations require the embedded XML, so the legacy hash ledger
    is unsupported even for a manifest with multiple source inputs.
    """
    source_inputs = [item for item in manifest["inputs"] if item["role"] == "source"]
    references = stage / "references"
    references.mkdir(parents=True, exist_ok=True)
    if len(source_inputs) == 1:
        if source is None:
            raise LegalOKFError("JLEGAL_OKF_SOURCE_REQUIRED")
        sha = source_inputs[0]["sha256"]
        raw = _read_bundle_source(Path(source))
        if _digest(raw) != sha:
            raise LegalOKFError("JLEGAL_OKF_SOURCE_MISMATCH")
        admission = _admit_source(raw, manifest)
        target = references / "source.xml"
        _atomic_bytes(target, raw)
        return "/references/source.xml", admission
    raise LegalOKFError("JLEGAL_OKF_RELATIONS_SOURCE_UNSUPPORTED")


def _source_frontmatter(node: LegalNode, source_resource: str, acquisition: dict[str, Any], conversion: dict[str, str], converted_at: str) -> dict[str, Any]:
    source = node.source.to_dict()
    return {
        "type": _type_for(node),
        "title": node.heading or node.label or f"{node.kind.value}: {node.locator}",
        "description": f"Source-preserving {node.kind.value} from Japanese legal XML.",
        "resource": f"jlegal://law/{quote(node.source.source_key or node.law_id, safe='')}/{node.node_id}",
        "sources": [
            {"id": "canonical-corpus", "resource": "/canonical/corpus.jsonl", "title": "Canonical JORI corpus"},
            {"id": "official-source", "resource": source_resource, "title": "Immutable source XML reference"},
        ],
        "generated": {"by": EXPORTER, "at": converted_at},
        "verified": [],
        "status": "draft",
        "x-jlegal-metadata": {
            "profile": PROFILE,
            "layer": "source",
            "law_id": node.law_id,
            "node_id": node.node_id,
            "version_id": node.version_id,
            "parent_id": node.parent_id,
            "kind": node.kind.value,
            "locator": node.locator,
            "ordinal": node.ordinal,
            "branch": list(node.branch),
            "content_sha256": text_sha256(node.text),
            "source": source,
            "temporal": node.temporal.to_dict(),
            "attributes": dict(node.attributes),
            "acquisition": acquisition,
            "conversion": conversion,
            "converted_at": converted_at,
        },
    }


def _source_body(node: LegalNode) -> str:
    begin = f"<!-- jlegal-source:{node.version_id}:begin -->"
    end = f"<!-- jlegal-source:{node.version_id}:end -->"
    return f"# {node.heading or node.label or node.locator}\n\n## Source text\n\n{begin}{node.text}{end}\n"


def _derived_frontmatter(nodes: list[LegalNode], source_resource: str, acquisition: dict[str, Any], conversion: dict[str, str], converted_at: str) -> dict[str, Any]:
    law_ids = sorted({node.law_id for node in nodes})
    return {
        "type": "AI-derived Legal Knowledge",
        "title": "Derived legal knowledge boundary",
        "description": "No AI-derived legal knowledge is included in this source-preserving export.",
        "resource": f"jlegal://derived/{quote(law_ids[0] if len(law_ids) == 1 else 'multi-law', safe='')}",
        "sources": [
            {"id": "canonical-corpus", "resource": "/canonical/corpus.jsonl", "title": "Canonical JORI corpus"},
            {"id": "official-source", "resource": source_resource, "title": "Immutable source XML reference"},
        ],
        "generated": {"by": EXPORTER, "at": converted_at},
        "verified": [],
        "status": "draft",
        "x-jlegal-metadata": {"profile": PROFILE, "layer": "derived", "source_version_ids": [], "content_policy": "none-generated", "acquisition": acquisition, "conversion": conversion, "converted_at": converted_at},
    }


def _bundle_manifest(root: Path, corpus_sha: str, input_manifest_sha: str, rights: dict[str, Any] | None = None) -> dict[str, Any]:
    paths = [path for path in root.rglob("*") if path.is_file() and path.relative_to(root).as_posix() != _MANIFEST]
    entries = [
        {"path": path.relative_to(root).as_posix(), "sha256": _digest(path.read_bytes())}
        for path in sorted(paths, key=lambda value: value.relative_to(root).as_posix())
    ]
    value = {
        "schema": BUNDLE_SCHEMA,
        "profile": PROFILE,
        "canonical_corpus_sha256": corpus_sha,
        "canonical_manifest_sha256": input_manifest_sha,
        "files": entries,
    }
    # The bundle never states rights of its own: it carries over exactly what
    # the canonical manifest asserts, and validate_okf compares the two.
    if rights is not None:
        value["rights"] = rights
    return value


def _index_label(node: LegalNode) -> str:
    """Keep the link intact and every character of the display text readable.

    Escape what can end or replace a label. A line break becomes a character
    reference, so that the entry stays on one line without losing it.
    """
    label = re.sub(r"[\\\[\]`<&]", r"\\\g<0>", node.heading or node.label or node.locator)
    return label.replace("\r", "&#13;").replace("\n", "&#10;")


def _index_content(nodes: list[LegalNode], source_resource: str) -> str:
    links = "\n".join(
        f"- [{_index_label(node)}](source/{node.version_id}.md) — {node.kind.value}"
        for node in sorted(nodes, key=lambda value: (value.node_id, value.version_id))
    )
    return (
        '---\nokf_version: "0.3"\n'
        "title: J-LEGAL-OKF Legal Knowledge Bundle\n"
        "description: A source-preserving Japanese national-law bundle for provision lookup and source verification.\n"
        "---\n\n# J-LEGAL-OKF legal knowledge bundle\n\n"
        f"Profile: `{PROFILE}`. Canonical source, structure, and derived knowledge are separated.\n\n"
        "# References\n\n"
        f"- [Immutable source reference]({source_resource.lstrip('/')})\n"
        "- [Generated bundle manifest](manifest.json)\n\n"
        f"# Legal concepts\n\n{links}\n\n"
        "# Derived knowledge\n\n"
        "- [Boundary](derived/knowledge.md) — no AI-derived content was generated.\n"
        f"- [Relations index](derived/relations.json) — definitions and references found by fixed extraction rules (`jlegal-relations/v1`, ruleset `{RULESET}`); not AI-generated.\n"
    )


def _copy_canonical(corpus: Path, manifest: Path, stage: Path) -> None:
    source_root = corpus.parent
    canonical = stage / "canonical"
    canonical.mkdir(parents=True, exist_ok=True)
    for name in ("corpus.jsonl", "crosswalk.jsonl", "projection.jsonl"):
        raw = (source_root / name).read_bytes()
        _atomic_bytes(canonical / name, raw)
    _atomic_bytes(canonical / "manifest.json", manifest.read_bytes())


def export_okf(corpus: str | Path, manifest: str | Path, out_dir: str | Path, *, source: str | Path | None = None) -> dict[str, Any]:
    """Export a verified canonical corpus as a deterministic, standalone bundle.

    ``source`` is the local file compiled into this corpus; it is required
    for a single-source corpus and embedded as ``references/source.xml``.
    """
    corpus_path = Path(corpus).resolve()
    manifest_path = Path(manifest).resolve()
    source_root = corpus_path.parent
    crosswalk_path = source_root / "crosswalk.jsonl"
    projection_path = source_root / "projection.jsonl"
    input_manifest = verify_manifest(corpus_path, manifest_path, crosswalk_path, projection_path)
    nodes = read_jsonl(corpus_path)
    validate_corpus(nodes, read_crosswalk(crosswalk_path))
    _require_egov_profile_corpus(input_manifest, nodes)
    acquisition = input_manifest["acquisition"]
    conversion = input_manifest["conversion"]
    converted_at = input_manifest["converted_at"]
    if not nodes:
        raise LegalOKFError("JLEGAL_OKF_CORPUS_EMPTY")
    # Links above the bundle are followed. The final name must be vacant, even
    # of a dangling link, or the result could not be validated at that path.
    requested = Path(out_dir).absolute()
    # The system resolves "x/.." only if x exists. Resolving it by name would
    # report success at a path that the caller cannot open.
    if ".." in requested.parts and not requested.parent.is_dir():
        raise LegalOKFError(f"JLEGAL_OKF_OUTPUT_PARENT: {requested}")
    # Resolve only the existing prefix. A non-strict resolve can silently
    # erase a missing step inside a symlink target such as "missing/..".
    ancestor = requested.parent
    while not os.path.lexists(ancestor) and ancestor != ancestor.parent:
        ancestor = ancestor.parent
    if not ancestor.is_dir():
        raise LegalOKFError(f"JLEGAL_OKF_OUTPUT_PARENT: {requested}")
    destination = ancestor.resolve(strict=True) / requested.relative_to(ancestor)
    if os.path.lexists(destination):
        raise LegalOKFError(f"JLEGAL_OKF_OUTPUT_EXISTS_REFUSED: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=destination.name + ".stage.", dir=destination.parent))
    try:
        _copy_canonical(corpus_path, manifest_path, stage)
        source_resource, admission = _source_reference(stage, source, input_manifest)
        relations = _build_relations(admission, nodes, input_manifest["corpus_sha256"])
        source_dir = stage / "source"
        source_dir.mkdir(parents=True, exist_ok=True)
        for node in sorted(nodes, key=lambda value: (value.node_id, value.version_id)):
            _atomic_bytes(source_dir / f"{node.version_id}.md", _concept(_source_frontmatter(node, source_resource, acquisition, conversion, converted_at), _source_body(node)))
        derived = stage / "derived"
        derived.mkdir(parents=True, exist_ok=True)
        _atomic_bytes(
            derived / "knowledge.md",
            _concept(_derived_frontmatter(nodes, source_resource, acquisition, conversion, converted_at), _DERIVED_BODY),
        )
        _atomic_bytes(derived / "relations.json", relations_bytes(relations))
        _atomic_bytes(stage / "index.md", _index_content(nodes, source_resource).encode("utf-8"))
        bundle_manifest = _bundle_manifest(stage, input_manifest["corpus_sha256"], _digest(manifest_path.read_bytes()), input_manifest.get("rights"))
        _atomic_bytes(stage / _MANIFEST, canonical_json(bundle_manifest) + b"\n")
        validate_okf(stage, verify_source=False)
        os.replace(stage, destination)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {"bundle": str(destination), "corpus_sha256": input_manifest["corpus_sha256"], "nodes": len(nodes), "profile": PROFILE, "relations": _relation_counts(relations)}


def _expected_files(root: Path) -> list[Path]:
    return sorted([path for path in root.rglob("*") if path.is_file() and path.relative_to(root).as_posix() != _MANIFEST], key=lambda value: value.relative_to(root).as_posix())


def _validate_bundle_manifest(root: Path, *, source_raw: bytes | None = None) -> dict[str, Any]:
    value = _json(root / _MANIFEST, "JLEGAL_OKF_MANIFEST")
    expected = {"schema", "profile", "canonical_corpus_sha256", "canonical_manifest_sha256", "files"}
    # _json already guarantees a dict written in canonical bytes.
    if "rights" in value:
        expected |= {"rights"}
    if set(value) != expected or value["schema"] != BUNDLE_SCHEMA or value["profile"] != PROFILE or not all(isinstance(value[key], str) and len(value[key]) == 64 for key in ("canonical_corpus_sha256", "canonical_manifest_sha256")) or type(value["files"]) is not list:
        raise LegalOKFError("JLEGAL_OKF_MANIFEST_SHAPE")
    if "rights" in value:
        try:
            _recorded_rights(value["rights"])
        except JLegalError as exc:
            raise LegalOKFError("JLEGAL_OKF_MANIFEST_SHAPE") from exc
    actual = [
        {"path": path.relative_to(root).as_posix(), "sha256": _digest(source_raw if source_raw is not None and path == root / "references" / "source.xml" else path.read_bytes())}
        for path in _expected_files(root)
    ]
    if value["files"] != actual:
        raise LegalOKFError("JLEGAL_OKF_MANIFEST_TAMPERED")
    return value


def _validate_index(root: Path, nodes: list[LegalNode], source_resource: str) -> None:
    raw = (root / "index.md").read_bytes().decode("utf-8")
    if raw != _index_content(nodes, source_resource):
        raise LegalOKFError("JLEGAL_OKF_INDEX")


def _validation_source_bytes(root: Path) -> bytes:
    """Select the required XML snapshot before any bundle file hashing."""
    xml = root / "references" / "source.xml"
    ref = root / "references" / "source-reference.json"
    xml_present = xml.exists() or xml.is_symlink()
    ref_present = ref.exists() or ref.is_symlink()
    if xml_present and ref_present:
        raise LegalOKFError("JLEGAL_OKF_FILE_SET")
    if ref_present:
        raise LegalOKFError("JLEGAL_OKF_RELATIONS_SOURCE_UNSUPPORTED")
    if not xml_present:
        raise LegalOKFError("JLEGAL_OKF_RELATIONS_SOURCE_REQUIRED")
    # lstat checks only the last component, so refuse a linked references/
    # directory before it can lead the read outside the bundle.
    if not stat.S_ISDIR((root / "references").lstat().st_mode):
        raise LegalOKFError("JLEGAL_OKF_SOURCE_UNAVAILABLE")
    return _read_bundle_source(xml)


def _validate_source_reference(root: Path, nodes: list[LegalNode], *, source_raw: bytes | None = None) -> str:
    """Compare the previously read source snapshot with canonical node hashes."""
    source_hashes = {node.source.sha256 for node in nodes}
    if source_raw is None:
        raise LegalOKFError("JLEGAL_OKF_RELATIONS_SOURCE_REQUIRED")
    if len(source_hashes) != 1 or _digest(source_raw) != next(iter(source_hashes)):
        raise LegalOKFError("JLEGAL_OKF_SOURCE_TAMPERED")
    return "/references/source.xml"


def _validate_relations(root: Path, admission: EgovAdmission, nodes: list[LegalNode], corpus_sha: str) -> dict[str, Any]:
    raw = (root / "derived" / "relations.json").read_bytes()
    try:
        parse_relations(raw)
    except RelationsError as exc:
        raise LegalOKFError("JLEGAL_OKF_RELATIONS_SHAPE") from exc
    rebuilt = _build_relations(admission, nodes, corpus_sha)
    if raw != relations_bytes(rebuilt):
        raise LegalOKFError("JLEGAL_OKF_RELATIONS_TAMPERED")
    return rebuilt


def _validate_source_concept(path: Path, node: LegalNode, source_resource: str, acquisition: dict[str, Any], conversion: dict[str, str], converted_at: str) -> None:
    frontmatter, body = _parse_concept(path)
    extension = frontmatter.get("x-jlegal-metadata")
    if type(extension) is not dict or set(extension) != _SOURCE_JLEGAL_FIELDS or extension.get("profile") != PROFILE or extension.get("layer") != "source":
        raise LegalOKFError(f"JLEGAL_OKF_SOURCE_EXTENSION:{path.name}")
    if set(frontmatter) != _SOURCE_STANDARD_FIELDS or not _same_fields(frontmatter, _source_frontmatter(node, source_resource, acquisition, conversion, converted_at)):
        raise LegalOKFError(f"JLEGAL_OKF_SOURCE_FIELDS:{path.name}")
    expected = {
        "law_id": node.law_id,
        "node_id": node.node_id,
        "version_id": node.version_id,
        "parent_id": node.parent_id,
        "kind": node.kind.value,
        "locator": node.locator,
        "ordinal": node.ordinal,
        "branch": list(node.branch),
        "content_sha256": text_sha256(node.text),
        "source": node.source.to_dict(),
        "temporal": node.temporal.to_dict(),
        "attributes": dict(node.attributes),
    }
    if any(extension.get(key) != value for key, value in expected.items()):
        raise LegalOKFError(f"JLEGAL_OKF_SOURCE_IDENTITY:{path.name}")
    # Compare the complete DB-DISPLAY-1 construction. Marker-looking text in
    # the known payload is data, including identical version-bound markers.
    if body != _source_body(node):
        raise LegalOKFError(f"JLEGAL_OKF_SOURCE_CONTENT:{path.name}")


def _validate_derived(root: Path, nodes: list[LegalNode], source_resource: str, acquisition: dict[str, Any], conversion: dict[str, str], converted_at: str) -> None:
    frontmatter, body = _parse_concept(root / "derived" / "knowledge.md")
    required = {"type", "title", "description", "resource", "sources", "generated", "verified", "status", "x-jlegal-metadata"}
    extension = frontmatter.get("x-jlegal-metadata")
    if set(frontmatter) != required or not _same_fields(frontmatter, _derived_frontmatter(nodes, source_resource, acquisition, conversion, converted_at)) or type(extension) is not dict or extension != {"profile": PROFILE, "layer": "derived", "source_version_ids": [], "content_policy": "none-generated", "acquisition": acquisition, "conversion": conversion, "converted_at": converted_at} or body != _DERIVED_BODY:
        raise LegalOKFError("JLEGAL_OKF_DERIVED")


def _expected_output_paths(nodes: list[LegalNode], source_resource: str) -> set[str]:
    return {
        "index.md",
        "canonical/corpus.jsonl",
        "canonical/crosswalk.jsonl",
        "canonical/projection.jsonl",
        "canonical/manifest.json",
        "derived/knowledge.md",
        "derived/relations.json",
        source_resource.lstrip("/"),
        *(f"source/{node.version_id}.md" for node in nodes),
    }


def _preflight_bundle(bundle: Path) -> Path:
    """Check a stationary tree before reading any bytes, including the manifest.

    The bundle path and everything below it must be real directories and
    regular files. Links above the bundle are the caller's own location, as
    for ``export_okf``, and are resolved once.
    """
    try:
        if not stat.S_ISDIR(bundle.lstat().st_mode):
            raise LegalOKFError("JLEGAL_OKF_BUNDLE_DIR")
        root = bundle.resolve(strict=True)
        pending = [root]
        while pending:
            for path in pending.pop().iterdir():
                mode = path.lstat().st_mode
                if stat.S_ISDIR(mode):
                    pending.append(path)
                elif not stat.S_ISREG(mode):
                    if path.relative_to(root).as_posix() in {"references", "references/source.xml"}:
                        raise LegalOKFError("JLEGAL_OKF_SOURCE_UNAVAILABLE")
                    raise LegalOKFError("JLEGAL_OKF_FILE_SET")
    except OSError as exc:
        raise LegalOKFError("JLEGAL_OKF_BUNDLE_DIR") from exc
    return root


def validate_okf(bundle: str | Path, *, verify_source: bool = False) -> dict[str, Any]:
    """Verify deterministic OKF shape, canonical links, source fidelity, and hashes.

    ``verify_source=True`` additionally re-converts the bundle's embedded
    ``references/source.xml`` (via ``verify_manifest(..., verify_inputs=True)``)
    and byte-compares the result against ``canonical/corpus.jsonl``,
    ``crosswalk.jsonl``, and ``projection.jsonl`` -- proving the canonical
    corpus was actually, validly derived from the embedded source, not merely
    that declared hashes agree with each other. Every bundle requires the
    single-source ``references/source.xml`` snapshot for its relations index.
    The replay re-reads that snapshot outside the normal read-once validation.
    """
    root = _preflight_bundle(Path(bundle))
    source_raw = _validation_source_bytes(root)
    bundle_manifest = _validate_bundle_manifest(root, source_raw=source_raw)
    canonical = root / "canonical"
    corpus_path = canonical / "corpus.jsonl"
    manifest_path = canonical / "manifest.json"
    crosswalk_path = canonical / "crosswalk.jsonl"
    projection_path = canonical / "projection.jsonl"
    try:
        manifest = verify_manifest(corpus_path, manifest_path, crosswalk_path, projection_path)
    except Exception as exc:
        raise LegalOKFError("JLEGAL_OKF_CANONICAL") from exc
    if manifest["corpus_sha256"] != bundle_manifest["canonical_corpus_sha256"] or _digest(manifest_path.read_bytes()) != bundle_manifest["canonical_manifest_sha256"]:
        raise LegalOKFError("JLEGAL_OKF_CANONICAL_TAMPERED")
    # Both directions: a bundle may neither invent a rights assertion the
    # canonical manifest does not make, nor drop one that it does.
    if bundle_manifest.get("rights") != manifest.get("rights"):
        raise LegalOKFError("JLEGAL_OKF_RIGHTS_MISMATCH")
    nodes = read_jsonl(corpus_path)
    validate_corpus(nodes, read_crosswalk(crosswalk_path))
    _require_egov_profile_corpus(manifest, nodes)
    acquisition = manifest["acquisition"]
    conversion = manifest["conversion"]
    converted_at = manifest["converted_at"]
    source_resource = _validate_source_reference(root, nodes, source_raw=source_raw)
    admission = _admit_source(source_raw, manifest)
    actual_output_paths = {path.relative_to(root).as_posix() for path in _expected_files(root)}
    if actual_output_paths != _expected_output_paths(nodes, source_resource):
        raise LegalOKFError("JLEGAL_OKF_FILE_SET")
    relations = _validate_relations(root, admission, nodes, manifest["corpus_sha256"])
    _validate_index(root, nodes, source_resource)
    expected_paths = {f"source/{node.version_id}.md" for node in nodes}
    actual_paths = {path.relative_to(root).as_posix() for path in (root / "source").glob("*.md")} if (root / "source").is_dir() else set()
    if actual_paths != expected_paths:
        raise LegalOKFError("JLEGAL_OKF_SOURCE_CONCEPT_SET")
    known_ids = {node.node_id for node in nodes}
    for node in nodes:
        if node.parent_id is not None and node.parent_id not in known_ids:
            raise LegalOKFError("JLEGAL_OKF_PARENT_LINK")
        _validate_source_concept(root / "source" / f"{node.version_id}.md", node, source_resource, acquisition, conversion, converted_at)
    _validate_derived(root, nodes, source_resource, acquisition, conversion, converted_at)
    if verify_source:
        if source_resource != "/references/source.xml":
            raise LegalOKFError("JLEGAL_OKF_VERIFY_SOURCE_UNSUPPORTED")
        try:
            verify_manifest(corpus_path, manifest_path, crosswalk_path, projection_path, verify_inputs=True, source=root / "references" / "source.xml")
        except Exception as exc:
            raise LegalOKFError("JLEGAL_OKF_CANONICAL") from exc
    return {"valid": True, "nodes": len(nodes), "profile": PROFILE, "source_resource": source_resource, "source_reverified": verify_source, "relations": _relation_counts(relations)}
