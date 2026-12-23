# Fixed-case artifact conformance

The suite checks submitted files independently of the converter. It imports no
producer model, adapter, pipeline, or bundle validator and runs no submitted
program. The reviewed catalog is
[`examples/conformance/cases.json`](../examples/conformance/cases.json), with
normative anchors, levels, methods and case links in
[`requirements-profile-0.6.0-draft.json`](../examples/conformance/requirements-profile-0.6.0-draft.json).

Passing means that these fixed artifacts meet the listed checks. It does not
prove arbitrary-input conformance, attest which implementation produced them,
or prove that a rejection record came from executing a program. In particular,
identical files submitted for two runs demonstrate artifact equality, not two
independently witnessed executions. Producer execution belongs to a separately
recorded measurement workflow.

## Three separately reported layers

| Layer | What is checked | What a pass means |
| --- | --- | --- |
| `okf_format` | UTF-8 Markdown, YAML 1.2 mappings, non-concepts skipped; reserved index frontmatter placement, an index heading at any level, and log date headings | Mechanical checks of the fixed official specification's format floor; no editorial or prose interpretation |
| `profile` | Fixed source bytes and explicit law key; every expected node, text, own XML attribute, parent, ordinal, branch, temporal field and UUID; projections, source concepts and their metadata, index links, build/source digests, the relations index's form and node binding, and cross-case relations | The listed fixed-case profile invariants hold |
| `jori_byte_regression` | Optional fixed reference hashes for all six normal cases under profile 0.6.0-draft | Exact compatibility with that JORI recipe; never required for another producer's common result |

The official source is [OKF v0.3 at commit
`527e81aff55992be21507e97004286789126f88c`](https://github.com/open-knowledge-format/open-knowledge-format/blob/527e81aff55992be21507e97004286789126f88c/SPEC.md#11-conformance).
The [format layer](okf-v0.3-mapping.md) accepts unknown types and extension keys, absent optional metadata,
bare `verified` mappings, missing indexes and broken links. It does not impose
JORI's generator name or title strings on this format layer. Optional metadata
recommendations, attested-computation execution, human review and legal meaning
are outside its claim. The specification digest is recorded in the requirements
catalog; the runner uses the reviewed local catalog and does not fetch it.

## Index entries

`INDEX_LINKS` requires an entry for every source page, the boundary page, the
relations index, the XML and the manifest. Every entry must name a regular
file in the bundle. A target that leaves the bundle, is absent, is external or
ends in a slash fails.

An entry starts in the first column: `-`, `*` or `+`, one to four spaces, then
`[label](target)`. Any text may follow, with or without a space. Brackets in a
label must be balanced, up to two levels, or escaped. A label has no code span
or HTML. A target has no title, angle brackets, parentheses, backslash or
character reference.

Outside fenced code, no other link may appear. An inline link elsewhere, a
reference link, a link definition, an autolink, HTML and an indented fence each
fail the check, because skipping them would hide a target. This includes the
text after an entry: an unescaped `<` before a letter, `/`, `!` or `?` fails,
even in a code span. The same applies to `<` followed by an email local
part and `@`, including when the address starts with a digit or punctuation.
A bare URL is text. This is a condition of the legal
profile. The `okf_format` layer still accepts broken links.

That layer needs one heading in each index: levels 1 to 6, or underlined text.
Headings in code, HTML or a list item do not count. The layer tracks block
boundaries without being a complete Markdown parser. It can miss underlined text
that directly follows a list item; a blank line or a `#` heading avoids this.

## Cases and immutable expectations

The catalog requires eight cases.

1. `matrix`: the existing 16-feature structure matrix, copied byte-for-byte.
2. `edges`: preserved U+3000/U+00A0, repeated spaces and leaf newlines; empty
   Sentence/structural nodes; absent promulgation day means unknown dates.
3. `appendix-alone`: the same matrix with its `AppdxStyle` sibling removed.
4. `relocated`: the matrix recipe repeated under another input/output directory.
5. `different-time`: the matrix with a different fixed conversion timestamp.
6. [`list-style`](../examples/conformance/sources/list-style.xml) exercises
   supplementary lists through `Sublist3`, empty and repeated text, ruby,
   columns, a CR reference, and forms with adjacent repeated figures.
   [The independent expected values](../examples/conformance/expected/list-style.json)
   fix every parent's text and the exact `@lists-v1` and `@figures-v1` strings.
   Resealing a changed sentence boundary or figure reference, including
   recomputed IDs, projections, relations and hashes, still gives
   `NODE_ATTRIBUTES`. Source replay separately rejects the changed corpus.
7. `tampered-source`: a matrix bundle whose embedded source bytes are changed.
   The runner itself must detect the mismatch; a bare rejection claim is
   insufficient. Other profile failures still fail this case.
8. `new-provision`: a schema-valid but unsupported nested amendment, with a
   rejection record carrying `EGOV_XML_UNSUPPORTED_STRUCTURE:NewProvision`.

The matrix covers missing article numbers, deletion, branch numbering, implicit
first paragraphs, all three イ・ロ・ハ subitems, supplementary and amendment
provisions, appendices, table hierarchy, effective-date prose, transitional
measures, and reference/incorporation/read-as/delegation sentences.
Exact per-node values in `expected/*.json` are source-authored test material;
tests never generate or update them through a converter. UUID formulas are
reimplemented with standard-library hashing, normalization and UUID primitives.
Conversion metadata can name another implementation, but must remain internally
consistent with its manifest and source concepts. `generated.by` can name any
exporter as `<producer>/<version>`; other forms fail `CONCEPT_METADATA`.
The index may use its own headings, labels and descriptions within the
[entry grammar](#index-entries). The [field mapping](okf-v0.3-mapping.md) lists the values
that stay fixed. Build provenance is recomputed
from the submitted recipe and declared inputs, not forced to a JORI digest.
All catalog recipes assert no rights area, so their wire contracts are
`jori-manifest/v5`, `jlegal-okf-bundle/v4` without a `rights` key, and
`jori-projection/v1`. Rights-bearing v6 cases require a separately reviewed
recipe; changing only a schema name cannot pass these no-rights cases.

The development [0.6.0-draft profile](jlegal-okf-profile-0.6.0-draft.md) requires
`jori-corpus/v4` and e-Gov adapter version string `"3"`. `NODE_SCHEMA` and
`ADAPTER_METADATA` reject old, unknown or malformed values; non-string adapter
versions additionally fail `MANIFEST_TYPES`. Converter name/version remain
producer-independent, with the supported profile required by
`CONVERTER_METADATA` and concept provenance checked by `CONCEPT_PROVENANCE`.

The relations index `derived/relations.json` is required (`RELATIONS_MISSING`).
The checker reads it with its own code: canonical bytes, no duplicate keys or
non-finite numbers (`RELATIONS_BYTES`); schema `jlegal-relations/v1` and the
accepted ruleset `1-dev` (`RELATIONS_VERSION`); key sets, types, value sets,
span lengths and record order from [profile §"Relations index"](jlegal-okf-profile-0.4.0-draft.md#relations-index)
(`RELATIONS_SHAPE`), but not target order or whether a slice matches its text; `source_sha256` against the catalog's trusted source hash
(`RELATIONS_SOURCE_DIGEST`) and `corpus_sha256` against the submitted corpus
(`RELATIONS_CORPUS_DIGEST`); and every node reference against the submitted
corpus node with the same `node_id` on all four identifiers, within one law
(`RELATIONS_BINDING`). It does not parse the source XML or rebuild the index,
so it cannot tell whether a well-formed, correctly bound index lists exactly
what the rules extract. The reference validator rebuilds the index for this
comparison. The `list-style` case has a `D2` definition in the main provision.
The other fixed exports have empty indexes. A temporary catalog adds
further definitions and references for comparison with the producer's
strict reader. A test loads the checker file alone in an isolated
interpreter and asserts that no `jlegal_okf` module is imported.

Every source concept must match the complete `DB-DISPLAY-1` construction,
including its canonical heading/label/locator title, markers and final LF.
`SOURCE_DISPLAY_CONTRACT` rejects commentary, markerless bodies, title or
payload changes and missing framing. Marker-like characters inside the known
payload are retained. `CONCEPT_TEXT` separately checks the content hash.
The parser preserves CR/CRLF inside the body; after the frontmatter delimiter
it excludes at most one optional LF or CRLF blank separator line. A second
blank line is part of the body and fails the grammar. Canonical node text is
always checked exactly against the immutable expected records.

Own XML attributes are required. The fixed expectations separately enumerate
optional copies of source-descendant `Delete` and `AmendLawNum` flags on
ancestors; these copies are not required, and unrelated attributes are rejected.
The normative profile requires preservation of meaningful attributes, but does
not require those flags to be duplicated on every ancestor. This allowance
does not relax any own-attribute, child-node, text, or identity assertion.

The full official [e-Gov v3 XSD](https://laws.e-gov.go.jp/file/XMLSchemaForJapaneseLaw_v3.xsd)
validated the four original XML inputs on 2026-09-19. On 2026-12-15 the
same complete schema validated all five distinct XML inputs including
`list-style`. It has no imports or includes. Its SHA-256 is
`f5e11ddb0d91c26232d6eb49a59001c3f5d418ef34fd2aef3b59223a6f633276`.
The schema is not distributed. All inputs are entirely invented, not legal
sources. An empty table cell uses a schema-valid empty `Sentence` child.

### Historical reference discrepancy and coordinated correction

Under profile 0.2.0-draft, the reference converter preserved a `Style` leaf as literal
`<Style>…</Style>` inside the appendix and root canonical text. The profile's
`JLEGAL-TEXT-PRESERVE-1` character-data rule does not specify this exception.
Accordingly, that unmodified reference submission reported `NODE_TEXT` for
`matrix`, `edges`, `relocated`, `different-time` and `tampered-source`.
`appendix-alone` and `new-provision` passed their profile checks; the matrix
passed the separate historical JORI byte golden. These observations remain
historical evidence; they never made markup an exception to the text rule.

Profile 0.3.0-draft corrected the renderer and enforced the complete display
grammar. All seven original cases exercised the real producer without a rendering
patch. The five original normal cases passed common checks, source replay and their
reference hashes. `tampered-source` passes the expected-detection test while
the input is rejected; `new-provision` passes the expected-rejection test while
conversion remains unsupported. Passing these tests does not accept those two
inputs.

A fixture-only producer stand-in changes only converter name/version. Its
artifacts pass the common checks and fail optional reference bytes. This is a
checker acceptance test, not evidence of a released second implementation.
The catalogs for [0.2.0-draft](../examples/conformance/cases-profile-0.2.0-draft.json),
[0.3.0-draft](../examples/conformance/cases-profile-0.3.0-draft.json) and
[0.4.0-draft](../examples/conformance/cases-profile-0.4.0-draft.json), their
[requirements](../examples/conformance/requirements.json) and old matrix goldens
remain byte-identical for historical reproduction. Existing source files,
expected records, their digests and all four cross-case relations remain unchanged.

## Acceptance contract and current gaps

The [deterministic acceptance contract](deterministic-bundle-contract.md)
defines count equality, full-node projection identity/version, strict display
and pending use requirements. The checker enforces `DB-COUNTS-1`: all four counts
must be nonnegative integers excluding booleans and equal the submitted data.
It counts every node record, distinct `law_id` values, crosswalk records and
projection records independently. The fixed cases still require an exactly
empty crosswalk file; a correctly counted nonempty crosswalk remains rejected.

Resealed mutation tests change each count separately, including incorrect zero,
negative, boolean and string values, so a digest failure cannot mask a missing
count predicate. A genuine zero crosswalk count passes. These tests retain the
fixture-only producer metadata described above.

The checker enforces `DB-PROJECTION-1/2` independently of producer helpers.
It matches projections by `(node_id, version_id)`, requires exactly one for
every non-law canonical version, and rejects duplicate pairs, missing or
surplus records and law-root projections with `PROJECTION_SET`. Copied fields
and source evidence remain checked by `PROJECTION_CONTENT` and
`PROJECTION_SOURCE`. The fixed cases have one version per node; using a pair
as the key does not establish general multi-version coverage.

`projection_version` must be exactly the string `"1"` (`PROJECTION_VERSION`).
The checker computes `projection_` plus the first 32 lowercase SHA-256 hex
digits of UTF-8 `version_id + "|full-node-v1|" + text`, without normalizing
text (`PROJECTION_IDENTITY`), and checks ID uniqueness separately
(`PROJECTION_ID_DUPLICATE`). These diagnostics can coexist; duplicate IDs do
not suppress identity checks. Invalid projection field types are rejected by
`PROJECTION_SCHEMA` before hashing or indexing them. Resealed tests cover
ID, version, pair, copied-field and type failures, keep record counts
consistent for set mutations, and retain positive empty/whitespace and
different-producer cases.

The ordinary `verify_canonical_artifacts()` rejects the same well-formed
projection mutations with `PROJECTION_DERIVATION_MISMATCH`; malformed fields
fail its `PROJECTION_LINE_<n>` reader. This agreement on acceptance does not
imply identical diagnostics. That artifact verifier accepts the unmodified
fixture-only producer's canonical files. `verify_manifest()` additionally
requires the reference converter metadata and rejects that producer with
`MANIFEST_ACQUISITION`; this reference-recipe restriction is separate from
common fixed-case conformance.

The implemented `DB-TEXT-1` and `DB-DISPLAY-1` checks use the independent
[text/display oracle](text-display-oracle.md) and complete-body mutation tests.
Execution attestation, additional parser limits and use eligibility remain
pending; fixed artifact checks do not imply any of those capabilities.

`requirements-profile-0.6.0-draft.json` records the count, projection,
text, display and reserved attribute requirements in its
`requirements` array. Its separate `contract_design` link remains non-executable
metadata. A design reference adds no executed test or guarantee.

## Submission and execution

Create a submission JSON file alongside its artifact directories. Paths are
POSIX relative paths beneath that file's directory: absolute paths, `..`,
Windows drive paths, symlinks and special files are rejected. Catalog fixture/oracle paths are
similarly confined to the catalog directory. Source and expected hashes protect
the reviewed catalog inputs; trust in the catalog itself remains the caller's
responsibility. Keep the catalog hash in any cited result.

```json
{
  "schema": "jlegal-conformance-submission/v1",
  "jori_byte_regression": false,
  "cases": [
    {
      "id": "matrix",
      "outcome": "artifacts",
      "source": "matrix/source.xml",
      "source_sha256": "c7018e5dc6546ccf3534d11d78e8bc613f14ab4b0cea81082679c4a4a7fcf8d0",
      "official_law_id": "SyntheticStructureMatrix001",
      "bundle": "matrix/bundle"
    }
  ]
}
```

This excerpt intentionally shows one entry; submitting it alone fails because
all eight case IDs are required. Duplicate or unknown IDs fail too. Use each
catalog case's exact source, law key, corpus ID and fixed `converted_at` recipe.
For `new-provision`, use `outcome: "rejected"` and a relative `rejection` file
instead of `bundle`. That JSON object contains `accepted: false`, `code`,
`source_sha256`, and `official_law_id`, matching the catalog case.

```bash
python -m jlegal_okf.assurance check \
  --catalog examples/conformance/cases.json \
  --submission submission.json --out-dir new-conformance-report
```

The output directory must not exist. `conformance.json` contains case/layer
statuses, safe diagnostic codes, relation checks, denominator counts and input
JSON digests, with no submitted filesystem paths or raw exception strings.
`conformance.md` is a readable counterpart. `common_passed` excludes the
optional reference-byte layer; `passed` includes it when requested. CLI exit 0
means passed, 1 means completed nonconformance, 2 invalid configuration and 3
runtime failure. Both an honest reference failure and a missing required case
therefore produce a nonzero result.

The bundle checker is bounded to 1,024 files and 16 MiB per file. It is a local
artifact reader, not an execution sandbox, authenticity authority, or exhaustive
hostile-input parser. Use immutable submitted trees while checking. External
tool results remain separate observations and cannot override this report.
