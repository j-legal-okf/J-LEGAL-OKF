# J-LEGAL-OKF Profile 0.6.0-draft

This national-law profile adopts [OKF v0.3](https://github.com/open-knowledge-format/open-knowledge-format/blob/527e81aff55992be21507e97004286789126f88c/SPEC.md).
It inherits [0.5.0-draft](jlegal-okf-profile-0.5.0-draft.md) including its
incorporated provisions. The tuple and projection below supersede conflicting
versions, metadata rules and historical examples. XML admission, identifier
formulas, the complete source display grammar, list and figure preservation,
rights assertions, input limits and exclusions are unchanged.

## Supported version tuple

| Component | Required value |
| --- | --- |
| Profile and admission | `J-LEGAL-OKF/0.6.0-draft` |
| Canonical e-Gov rows and adapter | `jori-corpus/v4`, `egov_xml` version string `"3"` |
| Converter | JORI Engine `0.3.0-draft` |
| Canonical manifest | `jori-manifest/v5` without rights, `jori-manifest/v6` with explicit rights |
| Projection | `jori-projection/v1`, string `"1"`, `full-node-v1` |
| Bundle | `jlegal-okf-bundle/v4`, OKF `"0.3"` |
| Reference exporter | `jlegal-okf-exporter/0.5.0-draft` |
| Relations | `jlegal-relations/v1`, provisional ruleset `1-dev` |

For the same XML and recipe, the canonical rows, node and version identifiers,
projection, crosswalk, relation records and source bodies retain their bytes.
The exporter row names the reference implementation. Another exporter records
its own `<producer>/<version>` in `generated.by`.
The profile changes conversion metadata, the build-options hash, both
manifests and concept provenance. Generic adapters remain outside export.

## Legal projection

The exact file set and one embedded XML snapshot from the inherited
[profile](jlegal-okf-profile-0.4.0-draft.md#bundle-file-set-and-source-requirement)
remain mandatory. See the [field mapping](okf-v0.3-mapping.md) for the
required values. Emit a new directory only. Never update an existing index,
discard another writer's extensions or follow a replacement pointer. This
profile produces no deprecated concepts or attested computations.

The root index must identify the format and purpose and link the required
files. Its headings, labels and descriptions are not prescribed. The
[entry grammar](conformance-suite.md#index-entries) applies. Each source and derived
page must have a nonempty type, title, description, resource, two sources,
generation record, empty verification list, draft status and exactly one
`x-jlegal-metadata` block. Its keys and values are those of the inherited
`jlegal` block under the new tuple. The old key is forbidden. The generation
instant is the canonical conversion instant, even on later export. Validation
does not imply a reviewer signed off. Rights are copied exactly between the
two manifests. A free-text rights record cannot by itself establish a valid
SPDX expression or a bundled license file, so this revision omits `license`.

The reference verifier checks the reference exporter's index bytes, the complete
source and derived metadata against canonical records, and the stored bodies.
It refuses a bundle path that is itself a symlink, and any symlink or special
file inside the bundle, before reading a stationary bundle. Links in parent
directories are followed, as in `export-okf`. Export refuses an output name
that already exists, including a dangling link.
Hold inputs immutable during validation. Use `validate-okf --verify-source`
to replay the original XML. The independent [fixed-case suite](conformance-suite.md)
checks a bounded subset on submitted artifacts and reports format, legal
profile and reference bytes separately.

## Migration

Recompile the original XML with the reviewed receipt, mapping, corpus ID,
conversion time and rights settings. Export to a fresh directory and verify
against the embedded source. Previous bundles require their historical
verifier. Changing the version label alone fails the profile checks.
