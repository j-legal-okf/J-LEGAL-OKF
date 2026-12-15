"""Reference implementation for consumers linking citations across bundles.

This example is outside the public API and carries no compatibility guarantee.
The caller chooses which bundles and law versions are available.

Display labels join the law title and citation surface. They may differ from
verbatim source excerpts when the title is separated by whitespace or shared
across an enumeration. The original positions are in the relations index's
evidence and citation title_start/title_end fields.

Every bundle is validated with validate_okf() before it is read; this example
then reads the same files again and assumes they are not replaced meanwhile.
"""

import argparse
from dataclasses import dataclass
from functools import cached_property
import hashlib
import json
from pathlib import Path
from xml.etree.ElementTree import Element

from jlegal_okf.egov import admit_egov_xml_bytes
from jlegal_okf.legal_okf import validate_okf
from jlegal_okf.model import LegalNode
from jlegal_okf.pipeline import read_jsonl
from jlegal_okf.relations import law_title, main_articles
from jlegal_okf.relations_index import bind_nodes, parse_relations


@dataclass
class _Bundle:
    law: Element
    nodes: list[LegalNode]
    title: str | None
    official_law_id: str | None
    source_sha256: str
    corpus_sha256: str

    @cached_property
    def articles(self):
        return main_articles(self.law)

    @cached_property
    def nodes_by_path(self):
        return bind_nodes(self.law, self.nodes)


def _read_bundle(root: Path) -> _Bundle:
    manifest = json.loads((root / "canonical/manifest.json").read_bytes())
    # validate_okf() has already checked the recipe; its mapping, when present,
    # supplies the law ID that the source XML may not carry itself.
    mapping = manifest["build_recipe"]["mapping"]
    admission = admit_egov_xml_bytes(
        (root / "references/source.xml").read_bytes(), law_id=mapping["law_id"] if mapping else None,
    )
    corpus = root / "canonical/corpus.jsonl"
    return _Bundle(
        law=admission.law,
        nodes=read_jsonl(corpus),
        title=law_title(admission.law),
        official_law_id=(manifest.get("acquisition") or {}).get("official_law_id"),
        source_sha256=admission.source_sha256,
        corpus_sha256=hashlib.sha256(corpus.read_bytes()).hexdigest(),
    )


def _link_reference(rule: str, citation: dict, candidates: list[_Bundle]) -> tuple[str, dict | None]:
    if rule == "X2":
        return "RANGE_NOT_EXPANDED", None
    if not candidates:
        return "NO_BUNDLE", None
    if len(candidates) > 1:
        return "AMBIGUOUS_BUNDLE", None
    bundle = candidates[0]
    key = (citation["article"], tuple(citation["branch"]))
    hits = [article for article in bundle.articles if article.key == key]
    if not hits:
        return "NO_ARTICLE", None
    if len(hits) > 1:
        return "AMBIGUOUS_ARTICLE", None
    if hits[0].inactive:
        return "INACTIVE_ARTICLE", None
    node = bundle.nodes_by_path[hits[0].path]
    return "LINKED", {
        "law_id": node.law_id,
        "node_id": node.node_id,
        "version_id": node.version_id,
        "locator": node.locator,
        "official_law_id": bundle.official_law_id,
        "source_sha256": bundle.source_sha256,
    }


def link_external_citations(referring_bundle, cited_bundles) -> list[dict]:
    """Validate the supplied bundles and return one display record per external citation."""
    referring_path = Path(referring_bundle)
    cited_paths = [Path(path) for path in cited_bundles]
    for path in (referring_path, *cited_paths):
        validate_okf(path)

    referring = _read_bundle(referring_path)
    by_title: dict[str, list[_Bundle]] = {}
    seen = set()
    for path in cited_paths:
        bundle = _read_bundle(path)
        if bundle.title is None or bundle.official_law_id in (None, referring.official_law_id):
            continue
        identity = (bundle.official_law_id, bundle.source_sha256, bundle.corpus_sha256)
        if identity not in seen:
            seen.add(identity)
            by_title.setdefault(bundle.title, []).append(bundle)

    document = parse_relations((referring_path / "derived/relations.json").read_bytes())
    links = []
    for reference in document["references"]:
        if reference["status"] != "external":
            continue
        rule, surface, citation = reference["rule_id"], reference["surface"], reference["citation"]
        title = citation["law_title"]
        reason, target = _link_reference(rule, citation, by_title.get(title, []))
        links.append({
            "rule_id": rule,
            "surface": surface,
            "evidence": reference["evidence"],
            "law_title": title,
            "article": citation["article"],
            "branch": citation["branch"],
            "status": "linked" if target is not None else "text",
            "reason": reason,
            "display": title + surface,
            "target": target,
        })
    return links


def main() -> None:
    parser = argparse.ArgumentParser(description="Link external citations across selected bundles.")
    parser.add_argument("referring_bundle", type=Path)
    parser.add_argument("cited_bundles", type=Path, nargs="*")
    args = parser.parse_args()
    print(json.dumps(link_external_citations(args.referring_bundle, args.cited_bundles), ensure_ascii=False))


if __name__ == "__main__":
    main()
