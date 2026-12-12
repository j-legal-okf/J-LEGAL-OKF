# J-LEGAL-OKF Profile 0.4.0-draft

## Status and purpose

This is the active normative profile for the public core. It supersedes
[0.3.0-draft](jlegal-okf-profile-0.3.0-draft.md), whose complete document remains
unchanged as historical evidence. J-LEGAL-OKF remains an unofficial draft for
source-preserving Japanese national-law bundles, without government or OKF
endorsement, legal interpretation, or a guarantee of legal accuracy.

This revision adds one derived file to every bundle: the relations index
`derived/relations.json`, which lists defined terms and provision references
found by fixed extraction rules in the embedded source XML. Producing and
checking that index requires the source XML inside the bundle, so the bundle
format moves to one new schema. Canonical text, identifiers and display rules
do not change.

The extraction rules are still being developed. Until they are fixed, the index
carries the working ruleset `1-dev`; see [Ruleset](#ruleset). Indexes made with
a working ruleset are provisional and are not a stable basis for downstream use.

## Normative inheritance and precedence

Every normative section of the unchanged 0.3.0-draft document is incorporated by
reference, except its supported version tuple, together with the 0.2.0-draft
sections that document incorporates. This table is exhaustive for inherited
normative sections.

| Inherited section of 0.3.0-draft | Scope retained |
| --- | --- |
| Normative inheritance and precedence | The 0.2.0-draft sections it incorporates, unchanged. |
| Preservation and scope | Source, hierarchy, temporal, rights and unsupported-structure boundaries; `NewProvision` rejection. |
| Preservation levels | Character-data rendering, structural whitespace, and CR/CRLF retention. |
| Complete source-display grammar | The exact version-bound source body and its reader rules. |
| Provenance, normalization, and validation policy | Identity inputs and formulas, old-schema rejection before replay, recompilation instead of in-place migration. |
| Rights metadata | The explicit four-field assertion contract. |
| Exclusions | Every inherited exclusion. |

The supported version tuple, the bundle file set and the relations index below
take precedence over conflicting version literals or file lists in inherited
text. Links in historical documents remain historical; their statements that an
earlier revision is active do not override this document.

## Supported version tuple

| Component | Required value |
| --- | --- |
| Profile and admission profile | `J-LEGAL-OKF/0.4.0-draft` |
| Canonical corpus | `jori-corpus/v3` |
| Reference converter | `JORI Engine` / `0.2.0-draft` |
| e-Gov adapter | `egov_xml` / string `"2"` |
| Reference exporter (`generated.by`) | `jlegal-okf-exporter/0.3.0-draft` |
| Projection | `jori-projection/v1`, string `"1"`, `full-node-v1` |
| Canonical manifest | `jori-manifest/v5` without rights; `jori-manifest/v6` with asserted rights |
| Bundle | `jlegal-okf-bundle/v3`, with or without rights |
| Relations index | `jlegal-relations/v1`, ruleset `1-dev` |

The converter and adapter versions are unchanged, and so are the canonical
corpus, crosswalk and projection bytes for the same source, recipe and inputs.
The profile literal still changes the canonical manifest's `conversion` and
build-options hash, the source concepts' provenance, and the outer bundle. One
bundle schema now covers both rights cases. A bundle has a `rights` key exactly
when its canonical manifest is v6, with the same four fields and values; a v5
bundle has no `rights` key, and `rights: null` is rejected. The earlier
`jlegal-okf-bundle/v1` and `v2` are not accepted.

The generic JSON/XML/HTML adapters remain outside this national-law export
profile, as before. Package versions and Git tags are independent.

## Bundle file set and source requirement

The validator requires exactly this file set: `index.md`, `manifest.json`, the
four `canonical/` files, `derived/knowledge.md`, `derived/relations.json`,
`references/source.xml`, and one `source/<version_id>.md` per canonical node.
The outer manifest's `files` list is compared with the directory first, so a
file added or removed without updating that list is
`JLEGAL_OKF_MANIFEST_TAMPERED`; a consistent list that still differs from the
required set is `JLEGAL_OKF_FILE_SET`.

The embedded source XML is the only accepted source. The earlier hash ledger
`references/source-reference.json` is refused: a bundle with only the ledger is
`JLEGAL_OKF_RELATIONS_SOURCE_UNSUPPORTED`, a bundle with neither file is
`JLEGAL_OKF_RELATIONS_SOURCE_REQUIRED`, and a bundle with both is
`JLEGAL_OKF_FILE_SET`. Before any bundle file is hashed, the validator checks
that `references/source.xml` is a regular file in a real `references`
directory and within the e-Gov limit of 64 MiB (`JLEGAL_OKF_SOURCE_TOO_LARGE`).
It reads the file once and uses the same bytes for the manifest hash, the
canonical source hash and the safe e-Gov admission
(`JLEGAL_OKF_SOURCE_ADMISSION` when admission fails). Neither export nor
validation fetches a source or substitutes an empty index.

## Relations index

One bundle has one relations index, built from its own embedded source XML and
its canonical nodes. Producing it needs no other law's bundle, and the index
copies no text or file location from another law.

### Document

The file is canonical JSON: UTF-8, keys sorted, no insignificant whitespace,
and exactly one final line feed (`canonical_json(document) + b"\n"`). Duplicate
keys, `NaN` and `Infinity` are not allowed. Only the keys listed here may
appear, every listed key is required unless the table says otherwise, and
`null` is never a value. An integer is never a boolean.

| Object | Keys |
| --- | --- |
| Root | `schema` (`jlegal-relations/v1`), `ruleset`, `source_sha256` (of the embedded source XML bytes), `corpus_sha256` (of `canonical/corpus.jsonl`), both lowercase 64-digit hexadecimal; `definitions`, `references`, `diagnostics` (arrays, empty when there is nothing to report). |
| Node | `law_id`, `node_id`, `version_id`, `locator`: nonempty strings equal to one canonical node on all four values. |
| Character evidence | `path`, `start`, `end`. `path` is the nonempty list of zero-based element-child indexes from the `Law` element to a `Sentence`; comments, text and processing instructions are not counted. |
| Structural evidence | `path` only, pointing to an `Item`. |
| Definition | `rule_id` (`D1`–`D5`), `source` (node of the item, paragraph or item subdivision that holds the definition), `defined_term`, `evidence` (character), `scope`. |
| Scope | `kind` and the keys it selects: `law` alone for the whole law; `node` with `target`, one node; `unresolved` with `surface`, the scope phrase as written (nonempty), and `reason` (`SCOPE_UNSUPPORTED` or `SCOPE_UNAVAILABLE`). |
| Reference | `rule_id`, `source`, `surface`, `evidence` (character), `status`, and exactly one key chosen by `status`: `targets` for `resolved` (rules `R1`–`R3`), `reason` for `unresolved` (rules `R1`–`R3`, `U1`, `U2`), `citation` for `external` (rules `X1`, `X2`). |
| Targets | A nonempty list of nodes without a repeated `node_id`, in document order. A target may carry `passages`, a nonempty list of distinct sentence paths. |
| Citation | `law_title`, `title_start`, `title_end`, `article` (1–9999), `branch` (list of 1–9999, empty for an unbranched article); for `X2` also `end_article` and `end_branch`, which `X1` must not have. |
| Diagnostic | `rule_id` (`D1`), `source` (node of the item), `reason` (`COLUMN_SHAPE`, `MIXED_TERM` or `EMPTY_TERM`), `evidence` (structural). |

A scope records the part of the law that the rules assign to the definition. It does not
encode that a clause beginning with 以下 applies only after its own position;
the definition's `evidence` gives that position. `SCOPE_UNSUPPORTED` keeps a
phrase the rules do not decide, such as a list or range of provisions;
`SCOPE_UNAVAILABLE` means the phrase names a level, such as この章, that has no
enclosing element of that kind.

An unresolved `reason` is one of `NO_TARGET`, `AMBIGUOUS_TARGET`,
`INACTIVE_TARGET`, `RELATIVE_NOT_CONTIGUOUS`, `PASSAGE_UNAVAILABLE`,
`SCOPE_UNCERTAIN`, `UNSUPPORTED_FORM` or `LAW_TYPE_MISMATCH`.

A target has `passages` only when the reference names part of a paragraph
(本文, ただし書 or 各号列記以外の部分). The target is then the paragraph's node,
and each path is a `Sentence` directly under that paragraph's
`ParagraphSentence`. A consumer must not read such a target as the whole
paragraph. `PASSAGE_UNAVAILABLE` means that the paragraph was found but its
markup does not tell which sentences are meant.

The format allows an `R3` record to be `resolved`, which the current rules never
produce: they always record `R3` as `unresolved`. This is reserved for later
rules; a consumer must still accept a resolved `R3`.

### Positions and order

`[start, end)` counts Unicode code points in the sentence's character data as
the XML parser returns it, after entity decoding and newline handling, and
before any whitespace removal or normalization; `0 <= start < end`. The slice
equals `defined_term` or `surface`. A citation's `[title_start, title_end)` is
in the same sentence, ends at or before `start`, and slices to `law_title`.
These are source-XML coordinates. A canonical node's text can include its
heading and descendants, so they are not offsets into node text.

Within each array the records are strictly increasing: definitions and
references by (`path` as a list of integers, then `start`, `end`, `rule_id`),
diagnostics by (`path`, `rule_id`, `reason`). Integer lists compare
lexicographically, and a shorter common prefix sorts first. The same term or
sentence appearing at two positions is kept as two records.

### Ruleset

The rules are those of `src/jlegal_okf/relations.py` `extract`: definitions
`D1` (items under a fixed definition preamble); `D2` (one quoted term in a
fixed sentence naming the law itself, in a sentence directly under
`ParagraphSentence`); `D3` (a clause 以下〔scopeにおいて〕〔単に〕「X」という。 that
follows （, 。 or 、 and ends with the ） closing the innermost （ open at 以下, in
a paragraph, item or item-subdivision sentence whose brackets are all
balanced); `D4` (an item subdivision whose whole sentence is X（…をいう。）,
optionally ending 以下同じ。 or 以下scopeにおいて同じ。 inside the bracket); and
`D5` (a sentence scopeにおいて「X」とは、…をいう。 directly under
`ParagraphSentence` that `D2` does not match, either because the scope is not
the law's self name or because the explanation contains balanced brackets);
with the `D1` diagnostics. `D1` and `D2` always have the scope `law`. For the
others: no scope phrase (a `D3` without one, or a `D4` ending 以下同じ。) or the
law's own self name gives `law`; この編, この章, この節, この款, この目, この条,
この項 and この号 give the nearest enclosing part, chapter, section, subsection,
division, article, paragraph or item; a `D4` with no 以下…同じ。 tail gives the
subdivision itself; any other phrase is `unresolved`. The phrase is compared
exactly as written, without trimming whitespace, so a padded この項 is
`SCOPE_UNSUPPORTED`. A phrase that is another law type's self name, or that
contains a bracket, means no definition is recorded. References are
`R1` (explicit self-law),
`R2` (the previous or next article, paragraph or item; after 前条 or 次条, a
stated paragraph or item, 各項 or 各号, or a list or range of paragraphs or of
items; after 前項 or 次項, 各号, an item, or a list or range of items, each list
linked only as a whole; 前N条, 前N項 or 前N号 with N of two or more, and 前各項 or
前各号; 本文, ただし書 or 各号列記以外の部分 of one paragraph named from 前条, 次条,
前項 or 次項, linked to that paragraph with `passages`; and 次の各号 or 当該各号 in
a sentence directly under `ParagraphSentence`, meaning every item of that paragraph), `R3` (a citation
without a law name, recorded as `SCOPE_UNCERTAIN` and never linked), `X1` and
`X2` (another law named by its plain title: one article, two articles joined by
及び, or a range), `U1` (needs context) and `U2` (recognised but not
supported). The forms these rules leave out are listed in
[known limitations](known-limitations.md#6-relations-index).

`ruleset` is `1-dev` while the rules are being developed, and `1-dev` is the
only accepted value now. Export and validation results report the counts of
definitions and of resolved, external and unresolved references together with
`ruleset` and `ruleset_provisional`; `ruleset_provisional` is `true` for `1-dev`
(`src/jlegal_okf/relations_index.py` `RULESET_PROVISIONAL`), so a consumer can
tell a provisional index from a fixed one without interpreting the string. The
plan is that, when the rules are fixed, the ruleset becomes `1` and `1-dev` is
refused, so indexes made now would have to be regenerated from the source XML.
That change will be a later profile revision, not part of this one.

### Validation

`validate_okf()` (`src/jlegal_okf/legal_okf.py` `validate_okf`) first reads the
index strictly: canonical bytes, key sets, types, value sets and record order,
the parts of this section that can be judged without the source XML
(`JLEGAL_OKF_RELATIONS_SHAPE`). It then rebuilds the index from the embedded
source XML and the canonical nodes with the same extractor and requires byte
equality (`JLEGAL_OKF_RELATIONS_TAMPERED`). Every other departure, such as a
node value, a slice that does not match its text, or a target order, is
therefore reported as `JLEGAL_OKF_RELATIONS_TAMPERED`. Binding each record to a node shares the
e-Gov adapter's structural walk and never matches by text; a source and corpus
that cannot be bound one-to-one is `JLEGAL_OKF_RELATIONS_BINDING`. A record's
own claim, or a value kept from generation, never substitutes for the rebuild.
`--verify-source` additionally replays the canonical compilation, as before.

The independent conformance checker reads the index without importing the
producer and reports `RELATIONS_MISSING`, `RELATIONS_BYTES`,
`RELATIONS_VERSION`, `RELATIONS_SHAPE`, `RELATIONS_SOURCE_DIGEST`,
`RELATIONS_CORPUS_DIGEST` and `RELATIONS_BINDING`; the binding check covers
every node in a record, including a definition's scope `target`. It does not
rebuild the index from the source XML; see [the conformance suite](conformance-suite.md).

### Reading the index

This subsection is informative.

To show a record, use its four node values to open the canonical node, and use
`path` with the character positions to highlight the source sentence. A
`resolved` record names nodes of the same law. An `external` record names
another law only by its cited title and article numbers: the index does not
decide which law or which version is meant, because that depends on the
versions an application holds. An `unresolved` record keeps the cited words
with a reason, and should be shown as text.

[`examples/external_citations/`](../examples/external_citations/README.md)
links `X1` citations to bundles that the caller selects. It is a reference
implementation for consumers, not a public API, and its behaviour may change.

## Old artifacts

Bundles of earlier profiles are not upgraded in place. Recompile the original
XML under this tuple to obtain a bundle with a relations index, and keep old
bundles with their pinned historical verifier for reproduction only. The
[0.3.0-draft catalog](../examples/conformance/cases-profile-0.3.0-draft.json)
and [its golden](../examples/fixtures/synthetic_egov_structure_matrix.profile-0.3.0-draft.golden.json)
remain unchanged; the current golden is described in
[the matrix note](synthetic-golden-matrix.md).

## Exclusions

The inherited exclusions remain. The relations index is not legal
interpretation: it does not judge which law a citation means, whether a
definition applies, or what a provision requires. It does not expand ranges, does not
check another law's existence, and uses no model or external service.
