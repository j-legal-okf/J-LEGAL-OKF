# OKF v0.3 projection and trust boundary

The [specification](https://github.com/open-knowledge-format/open-knowledge-format/blob/527e81aff55992be21507e97004286789126f88c/SPEC.md)
and SHA-256 are pinned in the [requirements catalog](../examples/conformance/requirements-profile-0.6.0-draft.json).
The [legal profile](jlegal-okf-profile-0.6.0-draft.md) narrows the interchange rules for reproducibility.

| OKF provision | Export and verification |
| --- | --- |
| §§3–4, 11 | UTF-8 Markdown, exact delimiter lines and YAML 1.2 Core scalar resolution. Duplicate keys are rejected at every nesting level. General checks skip non-concepts and dot paths. Unknown types, extensions and missing optional metadata do not invalidate that layer. |
| §4.1 | Source pages describe a Japanese Legal Document, Appendix or Provision. Title uses heading, label or kind and locator. Description is `Source-preserving <kind> from Japanese legal XML.` The derived page describes the boundary of AI-derived Legal Knowledge with fixed [title, description](okf-v0.2-mapping.md#1-okf-v02-standard-keys) and [body](#derived-page-body). The domain block uses `x-jlegal-metadata` at the top level. |
| §§5.1, 6 | Each page identifies its asset with `jlegal://law/<source-key-or-law-id>/<node-id>` or `jlegal://derived/<law-id>`. The two source IDs are `canonical-corpus` and `official-source`, with resources `/canonical/corpus.jsonl` and `/references/source.xml` and titles `Canonical JORI corpus` and `Immutable source XML reference`. Resolve relative links from their containing file and slash-prefixed paths from the bundle root. Never open external targets. |
| §§5.2–5.5, 7 | `generated.by` identifies the exporter as `<producer>/<version>`. `generated.at` equals UTC `converted_at`. The retrieval instant stays in acquisition. Every page has `verified: []` and `status: draft`. There is no freshness or legal validity inference. |
| §§8–9 | Root index metadata uses the values below. The body links to the source pages, XML, manifest, boundary and relations asset. Heading levels and wording are free within the [entry grammar](conformance-suite.md#index-entries). The reference exporter's own index is fixed byte for byte. Its labels use heading, label or locator, with a backslash before `\`, `[`, `]`, `<`, `&` and backticks. A line feed is `&#10;` and a carriage return is `&#13;`. No nested indexes or log are generated. |
| §§10–12 | No computation, attestation or trust upgrade. No legacy path fallback. Old artifacts and their historical verifiers remain separate. |

```yaml
okf_version: "0.3"
title: J-LEGAL-OKF Legal Knowledge Bundle
description: A source-preserving Japanese national-law bundle for provision lookup and source verification.
```

For advisory trust, a verification is current at or after the content change,
or when generation is absent. Older events are history. Only a current
`human:<id>` qualifies for human review. A team, process, tool or other
scheme can establish machine confirmation only. Without a current event the
tier is unverified. A malformed generation time cannot raise trust. The
legal export contract rejects injected confirmations, even if plausible.

This is a new-output producer and a bounded artifact checker. Their independent
readers restrict mappings to string keys, refuse aliases and non-core
tags, and limit nesting. The format layer is not a universal YAML or Markdown
validator. A broken link can pass that layer while failing a required legal
source check. No software license is inferred for the bundled content.

## Derived page body

After the closing `---` and one blank line, `derived/knowledge.md` contains
exactly this text. It ends with one LF, and nothing follows it.

````markdown
# Boundary

This bundle contains no model-generated legal interpretation, summary, or advice.

The relations index `derived/relations.json` lists definitions and references found by fixed extraction rules in the embedded source XML. Each record names canonical nodes and a position in the source XML. It is not legal interpretation.
````
