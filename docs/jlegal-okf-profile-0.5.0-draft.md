# J-LEGAL-OKF Profile 0.5.0-draft

## Status and purpose

This document specifies the development profile in this checkout. It covers
two additional e-Gov structures. A supplementary paragraph can retain the
boundaries of its lists, nested groups, columns and sentences. An appendix can
retain each figure reference and its position in a form. Both use existing
canonical nodes. Original XML bytes remain the authority for source markup.

J-LEGAL-OKF is an unofficial draft for Japanese national laws. This document
makes no claim of government or OKF endorsement, legal correctness, full XML
Schema validation or coverage of any collection of laws.

## Normative inheritance and precedence

Incorporate the following provisions of
[0.4.0-draft](jlegal-okf-profile-0.4.0-draft.md) by reference.

| Provision | Scope retained |
| --- | --- |
| Normative inheritance and precedence | All the 0.3.0-draft and 0.2.0-draft provisions incorporated there, including source scope, original bytes, character data, display, provenance, rights and exclusions, subject to the changes below. |
| Bundle file set and source requirement | Exact files, one embedded XML source, bounded admission and refusal of a hash ledger. |
| Relations index | Document, positions, order, provisional ruleset and validation. The reading guide remains informative. |
| Old artifacts and exclusions | Recompile from the original source. Historical artifacts require a pinned historical verifier. All prior exclusions remain. |

This revision's version tuple, bounded grammar, character-data rule,
reserved attributes, limits and verification rules take precedence wherever
earlier text conflicts. Historical version literals, claims about the active
profile and observations of equality across earlier versions apply only to
their original context. Keep the historical rule definitions and examples
unchanged. In particular, this revision replaces the use of
`JLEGAL-TEXT-PRESERVE-1` with `JLEGAL-TEXT-PRESERVE-2`. It retains
`JLEGAL-BYTE-PRESERVE-1`, `JLEGAL-DISPLAY-TRIM-1`, the
[complete display grammar](jlegal-okf-profile-0.3.0-draft.md#complete-source-display-grammar),
the [normalization rules](normalization-rules.md) `JLEGAL-NORM-1` through
`JLEGAL-NORM-5`, the node kinds and the identifier formulas.

## Supported version tuple

| Component | Required value |
| --- | --- |
| Profile and admission profile | `J-LEGAL-OKF/0.5.0-draft` |
| Reference converter | `JORI Engine` / `0.3.0-draft` |
| e-Gov adapter | `egov_xml` / string `"3"` |
| e-Gov canonical row | `jori-corpus/v4` |
| Canonical manifest | `jori-manifest/v5` without rights, `jori-manifest/v6` with an explicit rights assertion |
| Reference exporter, `generated.by` | `jlegal-okf-exporter/0.4.0-draft` |
| Projection | `jori-projection/v1`, string `"1"`, `full-node-v1` |
| Bundle | `jlegal-okf-bundle/v3` with `rights` exactly when the canonical manifest is v6 |
| Relations index | `jlegal-relations/v1`, provisional ruleset `1-dev` |

The acquisition and admission record schemas remain
`jlegal-egov-acquisition/v1` and `jlegal-egov-admission/v1`. Package and Git
versions are independent. The utility adapters `json`, `xml` and `html`
retain adapter string `"1"`, `jori-corpus/v3` and `jori-manifest/v3`.
They remain outside this national-law export profile. Non-e-Gov custom
adaptations retain their v3 row format and existing verification scope.

For each row, `source.adapter == "egov_xml"` requires v4 and every other
adapter requires v3. The manifest and every row must agree in both directions
on whether they use e-Gov. Check these conditions and the reference recipe
before replay. The independent [fixed-case checker](conformance-suite.md)
allows another converter's nonempty name and version with consistent
metadata. It still requires the specified profile, e-Gov adapter version and
row schema. Reference verification requires the exact reference recipe.

## Admission

Use the same rules inside a bare `Law` and the selected `Law` of an API v2
envelope, including re-admission of the embedded XML. Apply this grammar to
the new paths using unqualified elements and attributes. Namespace-qualified
lookalikes cannot substitute for these names. Existing handling of unrelated
`Column` and `Fig` elements and of text-only `Style` leaves continues.
Reject `NewProvision` everywhere, even empty, and continue to reject unknown
nontrivial branches. Empty wrappers, misplaced list tags and unreviewed
children inside the extension cannot use the historical unknown-leaf fallback.

The notation below uses `?` for zero or one, `*` for zero or more, `+` for
one or more, and `|` for alternatives. A sequence lists all direct child
elements in order. Only XML whitespace (space, tab, CR, LF) may occur between
elements or at the edges of a sequence with element-only content. Existing
siblings such as `Item` retain their own admission rules.

### Lists in supplementary paragraphs

The only eligible parent is `Law/LawBody/SupplProvision/Article/Paragraph`.
A paragraph containing a list must have the following child sequence.

```text
Paragraph            = ParagraphCaption? ParagraphNum ParagraphSentence Item+ List+
List                 = ListSentence Sublist1*
Sublist1             = Sublist1Sentence Sublist2*
Sublist2             = Sublist2Sentence Sublist3*
Sublist3             = Sublist3Sentence
each group sentence wrapper = Sentence+ | Column+
Column               = Sentence+
```

The four groups and their corresponding sentence wrappers have no
attributes. A wrapper must choose one alternative for all of its children.
`SentenceList` is never a substitute for `ListSentence`. Reject missing or
skipped levels, extra levels, empty groups, empty columns, mixed alternatives,
other legal hierarchies and all unlisted tags or attributes within a group.

| Element | Optional attributes and permitted values | Content |
| --- | --- | --- |
| `Column` | `Num` positive integer, `Align` one of `left`, `center`, `right`, `justify`, `LineBreak` one of `true`, `false`, `0`, `1` | One or more sentences |
| `Sentence` | `Num` positive integer, `Function` one of `main`, `proviso`, `Indent` one of `Paragraph`, `Item`, `Subitem1` through `Subitem10`, `WritingMode` one of `vertical`, `horizontal` | Text with optional `Ruby`, `Sup`, `Sub` and `Line` |
| `Line` | `Style` one of `dotted`, `double`, `none`, `solid` | Text with optional `Ruby`, `Sup` and `Sub` |
| `Ruby` | None | Text with zero or more `Rt` children |
| `Rt`, `Sup`, `Sub` | None | Text only |

Positive integers here use ASCII digits, with an optional leading plus sign
and optional leading zeros. At least one digit must be nonzero. Attribute
matching uses the parsed value without additional whitespace trimming.

### Figures in appendix forms

A `Style` with child elements is permitted only at
`Law/LawBody/AppdxStyle/StyleStruct/Style`. For an appendix containing such
a style, the surrounding sequences are as follows.

```text
AppdxStyle  = AppdxStyleTitle? RelatedArticleNum? StyleStruct* Remarks?
StyleStruct = StyleStructTitle? Remarks* Style Remarks*
```

`StyleStruct` and `StyleStructTitle` take no attributes. The latter is
restricted to character data. A title containing `Ruby` or `Line` is
outside this scope. A child-bearing `Style` has no attributes and consists
of character data interleaved with one or more direct `Fig` children.
Each `Fig` must be empty, including absence of whitespace text, with
exactly one `src` attribute containing a non-whitespace character. A `Fig`
directly under `AppdxStyle` or `StyleStruct` is misplaced.

Treat the parsed `src` as opaque, untrusted data. Preserve surrounding
characters, relative paths, punctuation and query strings. Never resolve,
fetch, open, expand, OCR or turn a reference into a link. The XML parser's
attribute processing applies before preservation. The original bytes retain
the source spelling of references and escapes.

## Character data

`JLEGAL-TEXT-PRESERVE-2` retains the inherited source-order concatenation
of parsed character data. Include `ListSentence` in the structural set.
In a non-leaf structural element omit only its own formatting text and
child tails composed entirely of XML whitespace. In the new element-only
sequences reject other direct character data. Retain all text contributed
by children, including empty sentences, mixed-content whitespace, U+3000,
NBSP, combining marks, ruby readings and following tails. Preserve a
`Style`'s initial text and every `Fig` tail even when entirely whitespace.
A figure adds no character, URL, separator or placeholder to the text.
Do not normalize, trim or serialize markup into canonical text.

Use the parser's character data after XML newline processing and character
reference expansion. A numeric CR reference contributes one CR. Preserve CR
and CRLF through storage and display. Canonical JSONL uses LF as its sole
record separator, with exactly one LF after each record and no blank
records. An empty crosswalk is zero bytes. U+0085, U+2028 and U+2029 in
text or references are data.

## Reserved attributes

Write the following attributes only on their owners and only when nonempty.
Each value is a string containing one canonical JSON array, compact UTF-8,
without a trailing newline or optional whitespace. Emit non-ASCII characters
literally. Use the inherited canonical JSON escaping rules. Integers exclude
booleans. Every path starts at its owner. Each step counts **all** direct
element children from one, excluding comments and processing instructions.
Legal numbering does not enter these paths. The relations index separately
counts from zero at `Law`.

### List boundaries

`JLEGAL-ATTR-LISTS-1` assigns `@lists-v1` to the `paragraph` node tagged
`Paragraph`. Store one record per group, in source order with each parent
before its children. Each record is `[path, mode, columns]`. The path has
one to four positive integer steps. Its first step is at least four for
the first `List`. Subsequent lists follow consecutively. A child group
starts at step two after its parent's sentence wrapper. Its following
siblings are consecutive. Paths must be unique and every ancestor must
precede its descendants in preorder.

For `mode` equal to `"Sentence"`, store one virtual column. For `"Column"`,
store every actual column in order. Every column holds one or more
`[start,end]` pairs giving zero-based, half-open Unicode code point ranges
in the **entire untrimmed paragraph text**. The prefix includes the caption,
display number, paragraph sentence and items where present. Empty sentences
have equal endpoints. All ranges must be adjacent across sentences, columns
and groups. The last end must equal the paragraph length. Do not copy the
sentence text into this attribute.

With three preceding code points and two sentences of lengths two and one
in a fourth-child list, the attribute string contains the following JSON.

```json
[[[4],"Sentence",[[[3,5],[5,6]]]]]
```

### Figure references

`JLEGAL-ATTR-FIGURES-1` assigns `@figures-v1` to the `appendix` node tagged
`AppdxStyle`. Each occurrence gives `[path, offset, src]`. The three positive
steps locate the `StyleStruct`, its sole `Style` and the `Fig`. Record every
figure in source order. Within each style the last step starts at one and
increments by one. A later structure may skip text-only structures. Different
styles cannot share a structure. Reject duplicate paths.

Count Unicode code points preceding the figure within **that style only**,
starting at zero for each style. Offsets are nonnegative and nondecreasing
within the style. The sum of the last offsets across styles cannot exceed
the appendix text length. Keep repeated references and equal positions as
distinct occurrences. Two consecutive figures at the start of the first
style in an untitled appendix may therefore give this value.

```json
[[[1,1,1],0,"a.svg"],[[1,1,2],0,"a.svg"]]
```

## Limits

The following inclusive limits apply to the extension during XML admission
and e-Gov canonical reading. Count across all owners in one law, including
all its rows during a read. A group is one `List` or `Sublist1` through
`Sublist3`. Count only actual list columns and list sentences.

| Quantity | Inclusive maximum | Diagnostic |
| --- | ---: | --- |
| Groups | 10,000 | `EGOV_XML_LIMIT_LIST_GROUPS` |
| Actual columns | 10,000 | `EGOV_XML_LIMIT_LIST_COLUMNS` |
| Sentences | 50,000 | `EGOV_XML_LIMIT_LIST_SENTENCES` |
| Figures | 10,000 | `EGOV_XML_LIMIT_FIGURES` |
| One parsed `src` | 4,096 UTF-8 bytes | `EGOV_XML_LIMIT_FIGURE_SRC_BYTES` |
| One compact reserved JSON value | 1 MiB | `EGOV_XML_LIMIT_ATTRIBUTE_BYTES` |
| All compact reserved values together | 4 MiB | `EGOV_XML_LIMIT_TOTAL_ATTRIBUTE_BYTES` |

Count the inner JSON in UTF-8, including punctuation and escapes, before
the outer row's string escaping. Charge the values during construction and
check both byte limits before decoding an embedded JSON array on read.
The XML input limits remain 64 MiB, depth 128 and 250,000 elements. These
limits leave the general cost of reading complete artifacts and the outer
row outside their scope. They provide no process memory or latency guarantee.

## Identity, projection and verification

The extension creates no nodes or additional files. The reserved attributes
participate in the owner's `version_id`. Moving a sentence boundary while
preserving the text, or changing only a figure reference, changes that
owner's version at adaptation. Compilation also binds the input digest
through `build_provenance_sha256` on every node, so changed XML bytes affect
every compiled version. Stable locators and `node_id` values do not imply
stable version IDs. Changing a schema label alone is outside the identity
formula.

The projection contains no attributes. Use its `version_id` to read the
canonical row and `source/<version_id>.md`, whose `jlegal.attributes` must
match the row. The complete source body still contains the canonical text.
The inherited relations extractor does not search supplementary lists,
appendix text or figure references for definitions or citations.

Unsupported structure fails with `EGOV_XML_UNSUPPORTED_STRUCTURE:<tag>`.
The ordinary admission and compilation commands report these input failures
and limit violations with exit 2. Reserved attribute syntax is checked on
read, including owner, tag, canonical spelling, type, order, ranges and
limits. A well-formed but false attribute, or an omitted attribute, can
survive ordinary consistency checks after regenerating versions, projections,
concepts, relations and digests. Establish correspondence with XML by
running `jlegal validate --verify-inputs --source …` on the corpus or
`jlegal validate-okf … --verify-source` on the bundle. Replay compares the
canonical products byte for byte. A corpus mismatch is
`MANIFEST_REBUILD_CORPUS`, wrapped as `JLEGAL_OKF_CANONICAL` by the bundle
validator. The independent fixed-case checker instead compares these values
to [source-authored expectations](../examples/conformance/expected/list-style.json)
and reports `NODE_ATTRIBUTES` for disagreement.

## Reproduction and earlier artifacts

Follow the [offline recipe](../README.md#offline-list-and-figure-example)
for the [invented source](../examples/conformance/sources/list-style.xml).
Use the original XML bytes, explicit source law ID, corpus ID, fixed UTC
conversion time, mapping, receipt and rights assertions as applicable. Build
in a new directory, export with that source and replay the embedded source.
For exact repetition pin the code and dependencies and compare all relative
filenames and bytes.

Keep earlier artifacts with their historical code and dependencies.
Recompile and re-export from original XML for this revision. Rewriting
schema, profile or digest fields in place cannot migrate a bundle. The
[0.4.0-draft catalog](../examples/conformance/cases-profile-0.4.0-draft.json),
its [requirements](../examples/conformance/requirements.json) and
[golden](../examples/fixtures/synthetic_egov_structure_matrix.profile-0.4.0-draft.golden.json)
remain historical evidence.

## Exclusions

All inherited exclusions apply. Figure contents, OCR, additional citation
or definition rules, legal interpretation, authenticity, execution
attestation and use-eligibility judgments are outside this revision.
