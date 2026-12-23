# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
[Semantic Versioning](https://semver.org/spec/v2.0.0.html) governs git tags
(for example `v0.1.0-draft.1`); [PEP 440](https://peps.python.org/pep-0440/)
governs the Python package version recorded in `pyproject.toml` (for example
`0.1.0.dev1`). The two are related but not identical, and a tag is cut on a
different trigger than a package version bump. See README.md
["Versioning"](README.md#versioning) for the full set of version systems
this project tracks, including the profile and wire schema versions that
neither SemVer nor PEP 440 governs.

## [Unreleased]

This development checkout uses profile 0.6.0-draft.

### Changed for OKF v0.3

- [Profile 0.6](docs/jlegal-okf-profile-0.6.0-draft.md) requires bundle v4,
  root metadata, conversion-bound generation times and `x-jlegal-metadata`.
  Rebuild from XML. The old external tool is disabled. Independent checks
  distinguish general format from strict legal artifacts.
- The conformance suite checks concept metadata and index links. It accepts
  another exporter's name and index wording.
- `validate-okf` refuses links and special files in the bundle before reading
  any file. The bundle path itself must not be a link. Links in parent
  directories remain allowed.
- `export-okf` refuses an output name that is a dangling link. It used to
  create the bundle at the link's target. It also refuses a path with `..`
  whose parent does not exist, because the result could not be opened there.
- Index labels escape a backslash, square bracket, backtick, `<` or `&` in a
  heading and write a line break as `&#10;` or `&#13;`. A law title with `]` or
  a blank line used to break its link. Other index entries keep their bytes.

Entries for earlier
transitions retain their original scope. The historical profiles, catalogs
and goldens remain available for reproduction with their pinned verifiers.

### Added

- The [0.5.0-draft profile](docs/jlegal-okf-profile-0.5.0-draft.md) specifies
  `JLEGAL-TEXT-PRESERVE-2`, `JLEGAL-ATTR-LISTS-1` and `JLEGAL-ATTR-FIGURES-1`.
  Eligible supplementary paragraphs record nested list, column and sentence
  boundaries. Appendix forms record each opaque figure reference and position.
  The converter never opens figure targets. Original XML and source-display
  rules remain intact.
- A source-authored `list-style` case, new requirements catalog and matrix
  golden cover the development tuple. Tests check inclusive per-law limits,
  replay after resealing false attributes and the historical artifact hashes.

- `derived/relations.json` (`jlegal-relations/v1`) in every exported bundle:
  defined terms (`D1`–`D5`, each with the scope the rules assign) and
  provision references (`R1`–`R3`, `X1`, `X2`,
  `U1`, `U2`) found by fixed rules in the embedded source XML, each bound to
  the four identifiers of a canonical node and to a code-point position in the
  source sentence. A reference to the 本文, ただし書 or 各号列記以外の部分 of a
  paragraph also lists the selected sentences (`passages`).
  `validate-okf` reads the index strictly and rebuilds it from
  the embedded XML and canonical nodes, requiring byte equality
  (`JLEGAL_OKF_RELATIONS_SHAPE`, `JLEGAL_OKF_RELATIONS_TAMPERED`,
  `JLEGAL_OKF_RELATIONS_BINDING`). Export and validation results, including
  isolated export, add a `relations` object with the ruleset, a
  `ruleset_provisional` flag and the counts of definitions and of resolved,
  external and unresolved references. The ruleset is the provisional `1-dev`;
  indexes must be regenerated when the rules are fixed. See
  [the profile](docs/jlegal-okf-profile-0.4.0-draft.md#relations-index) and
  [known limitations](docs/known-limitations.md#6-relations-index).
- The then-active `docs/jlegal-okf-profile-0.4.0-draft.md`, incorporating the
  0.3.0-draft sections by reference and adding the bundle file set, the source
  requirement and the relations index contract.
- The independent conformance checker requires and checks the relations index
  without importing the producer: `RELATIONS_MISSING`, `RELATIONS_BYTES`,
  `RELATIONS_VERSION`, `RELATIONS_SHAPE`, `RELATIONS_SOURCE_DIGEST`,
  `RELATIONS_CORPUS_DIGEST` and `RELATIONS_BINDING`. It does not rebuild the
  index from source.
- `examples/external_citations/`, a reference implementation (not a public API)
  that links `X1` citations to bundles the caller selects, with invented laws
  and an acceptance test running the same code. Source distributions now include
  `.py` and `.md` files under `examples/`; wheels still exclude `examples/`.
- `relations.law_title()`, `relations.main_articles()` and
  `relations_index.bind_nodes()`, so consumers reuse the extractor's title,
  article-number and binding rules. They are not exported from `jlegal_okf`.

- `jlegal compile --isolated` and `jlegal export-okf --isolated`, with the
  Python APIs `compile_isolated` / `export_isolated`: the same generation and
  validation run in a child process limited to 60 s CPU, 120 s elapsed time and
  1 GiB virtual address space by default (`--cpu-seconds`, `--wall-seconds`,
  `--address-space-bytes`), and the result is published with
  `renameat2(RENAME_NOREPLACE)`, refusing rather than replacing a concurrently
  created destination. Accepted output bytes equal the ordinary path's.
  Failures carry only fixed `ISOLATED_*` / `PUBLICATION_*` codes; an input the
  ordinary command rejects with exit 2 becomes `ISOLATED_INPUT_REFUSED` with
  exit 3. Resource options without `--isolated` and invalid limits exit 2
  (`ISOLATED_OPTIONS_REQUIRE_ISOLATED`, `ISOLATED_LIMITS_INVALID`). Linux only;
  not a sandbox (no network isolation, RSS or aggregate descendant limit).
  Commands and APIs without `--isolated` are unchanged. See the
  [security policy](SECURITY.md#isolated-compilation-and-export).

- Shared structured-input limits: source JSON at 64 MiB / depth 128 /
  250,000 structural tokens; mapping YAML/JSON and acquisition/rights JSON
  options at 1 MiB / depth 32 / 10,000 tokens, plus a 1 MiB canonical option
  byte cap and 4096-bit integers. JSON lexical and YAML event checks run
  before object construction. Public adapter/compile API graphs are checked
  without recursion before comparisons and canonical encoding, including
  e-Gov adapter metadata. Mapping-file hash rereads use the bounded reader.
- Shared `input_limits.py` for local XML/XHTML and e-Gov XML: same-descriptor
  regular-file reads capped at 64 MiB, nonblocking POSIX opens, DTD/entity/
  external-reference rejection, and pre-construction limits of depth 128
  (root 1) and 250,000 elements. Small boundary and failure-path tests cover
  admission, adapters, sniffing, fetch parsing and inventory identity.
- The then-active `docs/jlegal-okf-profile-0.3.0-draft.md`, with explicit inheritance
  from the preserved prior profile, complete source-display grammar and old-
  artifact rejection/recompilation policy. Independent text/display fixtures
  and producer/parser acceptance tests cover character data, literal markers,
  CR/CRLF, whitespace and complete-body mutations.
- A separately named 0.3.0-draft matrix golden and reference hashes for all five
  normal fixed cases, verified against the unchanged source-authored expected
  records. The old matrix golden and byte-identical
  `cases-profile-0.2.0-draft.json` remain historical evidence.

- Offline assurance inventory and measurement commands with frozen input
  hashes, explicit law identities, failure-preserving denominators, bounded
  subprocesses, verified implementation locks and full-file reproducibility.
  Optional external-validator integration pins source revision and hashes,
  records its judgment separately, and checks that bundles are unchanged.
- Independent artifact submission checks and requirement/case catalogs;
  see `docs/conformance-suite.md` for their bounded coverage.
- `jlegal compile --converted-at` to fix conversion provenance timestamps;
  CI now compares manifests and complete exported bundles across repeats.

- `docs/jlegal-okf-profile-0.2.0-draft.md`, the normative profile revision
  covering the changes below. `docs/jlegal-okf-profile-0.1.0-draft.md` is
  kept, unedited beyond a pointer to the newer document, as the record of the
  contract 0.1.0-draft defined; it is no longer in force.

### Changed

- **Breaking, profile 0.5.0-draft** moves e-Gov rows to `jori-corpus/v4`,
  adapter `"3"`, converter `JORI Engine` / `0.3.0-draft` and exporter
  `jlegal-okf-exporter/0.4.0-draft`. Recompile from the original XML and
  replay the new bundle. Mixed row, adapter and recipe versions fail before
  replay. The new attributes affect their owner's version. Changed XML
  affects all compiled versions through input provenance. The row schema
  changes corpus and relations digests even when node IDs and projection
  bytes stay fixed. The bundle file set, relation extraction rules, v5/v6
  manifest schemas, generic v3 rows and projection formula stay unchanged.
- Admission refuses misplaced and incomplete lists and unsupported figure
  forms. Canonical JSONL reading preserves U+0085, U+2028 and U+2029 inside
  strings and splits records only at LF.

- **Breaking, profile 0.4.0-draft**: profile `J-LEGAL-OKF/0.4.0-draft`, exporter
  `jlegal-okf-exporter/0.3.0-draft` and bundle `jlegal-okf-bundle/v3`, which
  carries a `rights` key exactly when the canonical manifest is v6; bundle `v1`
  and `v2` are refused. The converter, adapters, corpus, projection and
  canonical manifest schemas are unchanged, and so are canonical corpus,
  crosswalk and projection bytes. A bundle must embed `references/source.xml`:
  the `references/source-reference.json` ledger alone is
  `JLEGAL_OKF_RELATIONS_SOURCE_UNSUPPORTED`, no source is
  `JLEGAL_OKF_RELATIONS_SOURCE_REQUIRED`, both are `JLEGAL_OKF_FILE_SET`.
  Validation checks the embedded XML's file type and 64 MiB limit before
  hashing any bundle file (`JLEGAL_OKF_SOURCE_TOO_LARGE`) and admits the same
  bytes (`JLEGAL_OKF_SOURCE_ADMISSION`). Recompile and re-export from the
  original XML; the 0.3.0-draft golden, catalog and profile document are kept.

- Compilation now verifies the four written stage files against their expected
  bytes, rejects missing/extra/nonregular entries and symlinks, and checks disk
  canonical artifacts and corpus structure before publishing. Supported public
  adapters additionally pass manifest validation; custom adaptations keep the
  common checks without extending public manifest support. File-set/type and
  byte failures use `STAGED_OUTPUT_FILE_SET` and `STAGED_OUTPUT_MISMATCH`.
- OKF export now runs existing ordinary bundle validation before final rename,
  retaining its diagnostics and scope, without source re-compilation or new
  filesystem-shape guarantees. Both producers attempt stage cleanup for
  `BaseException`, including `KeyboardInterrupt` and `SystemExit`, and re-raise
  the original failure. Interruption after final rename preserves the complete
  validated final output. Accepted output bytes, IDs and version tuples remain
  unchanged. OS deletion denial, repeated interrupts, `SIGKILL`, power loss,
  hostile filesystems, concurrent empty-directory replacement and hard resource
  isolation remain outside these guarantees; see [known limitations](docs/known-limitations.md#5-output-publication-and-interruption).
- Previously accepted over-limit structured inputs, YAML aliases, cyclic or
  custom API values, nonfinite numbers (including JSON float overflow) and
  lone surrogates are intentionally refused with stable `INPUT_*` diagnostics.
  Shared graph references count at each occurrence; all limits are inclusive.
  Source JSON UTF-8/16/32 decoding and CLI UTF-8 option-file behavior remain.
  Long inline mappings no longer fail as overlong filesystem names. Accepted
  inputs retain their source bytes, IDs, version tuple and canonical outputs.
  These are compile-input limits; general artifact readers, hard CPU/memory/
  wall-clock isolation and output completion on failure remain outside them.
- Generic XML/XHTML now reject DTD declarations with
  `ADAPTER_XML_DTD_OR_ENTITY_FORBIDDEN` /
  `ADAPTER_HTML_DTD_OR_ENTITY_FORBIDDEN`; XML syntax errors consistently use
  `ADAPTER_XML_PARSE`. File refusals use `INPUT_UNAVAILABLE`,
  `INPUT_NOT_REGULAR`, `INPUT_TOO_LARGE`; existing e-Gov file and fetch
  diagnostics remain. Depth/element refusals use `INPUT_XML_DEPTH_LIMIT` /
  `INPUT_XML_ELEMENT_LIMIT`, including inventory status and safe survey
  diagnostics. Rejected inputs remain in inventory denominators.
  Previously accepted DTD-bearing or over-limit XML is intentionally refused.
  Accepted input retains its source bytes, character data, identifiers,
  version tuple and artifact hashes. JSON/YAML and conversion-option limits
  are added separately above; hard process isolation remains outside scope.
  Security documentation
  now accurately describes the existing fetch stream cap and its decompression
  limits; no fetch streaming mechanism is introduced by this change.
- **Breaking, profile 0.3.0-draft**: e-Gov text rendering now concatenates only
  source character data, correcting Style/Ruby/Rt/Sup/Sub/Line markup emission.
  The existing whitespace and identity rules are unchanged. Corpus schema is
  now `jori-corpus/v3`, converter `JORI Engine` / `0.2.0-draft`, e-Gov adapter
  `"2"`, and exporter `jlegal-okf-exporter/0.2.0-draft`. Generic adapters stay
  at `"1"`; projection, manifest and bundle schema/policy versions are unchanged.
- Source concepts require the complete DB-DISPLAY-1 body; markerless fallback,
  added prose and title substitutions fail. Same-version marker strings inside
  known payload are retained. Readers preserve canonical CR/CRLF, excluding
  at most one optional blank separator after frontmatter. The independent
  checker adds `SOURCE_DISPLAY_CONTRACT` separately from `CONCEPT_TEXT`, and
  `ADAPTER_METADATA` for unsupported e-Gov versions.
- Old and mixed tuples fail before replay. Recompile original XML under the new
  recipe; do not relabel old artifacts in place. For the fixed 41-node matrix,
  all node IDs, 39 version IDs and 39 of 40 projection IDs remain unchanged;
  corrected Style text changes the law-root and appendix versions and the
  appendix projection. Complete file-hash effects are described in
  `docs/synthetic-golden-matrix.md`. Package and Git tag versions are unchanged.

- The independent fixed-case checker now enforces the existing full-node
  projection ID formula, exact version `"1"`, ID uniqueness and one-to-one
  `(node_id, version_id)` mapping. Resealed mutation tests compare rejection
  with the ordinary artifact verifier and preserve acceptance of distinct
  producer metadata. This strengthens validation without changing producer
  bytes, wire schemas or golden values at that earlier step; the Style
  discrepancy was subsequently corrected by the 0.3.0-draft transition above.
- **Breaking**: an empty structural node's canonical `text` is now `""`
  instead of that element's own XML serialization. An empty structural node
  is one whose rendered text is empty, such as an appendix-table cell written
  as `<TableColumn/>`; the profile's "Preservation levels" section defines the
  term. `LegalNode` used to reject `text == ""` (`NODE_TEXT_EMPTY`), and
  `egov_xml_adapter()` filled such a node's text with the element's own
  serialization to satisfy that check, so canonical text could carry markup
  the source never contained. `LegalNode` now accepts `text == ""`; the
  remaining check covers only `jurisdiction`, `authority`, and `locator` and
  is named `NODE_IDENTIFIER_EMPTY`.
- `RetrievalDocument` no longer requires non-empty `text` (it must still be a
  `str`), so a node whose `text` is `""` is still projected one to one.
- Among the bundled adapters, the generic `json` adapter now also accepts a
  node `text` of `""`. The generic `xml` and `html` adapters do not: their
  field mapping turns an empty value into `None`, which `LegalNode` rejects as
  `NODE_STRING`, as before.
- **Breaking**: the canonical corpus schema is `jori-corpus/v2` (was
  `jori-corpus/v1`) and the profile ID is `J-LEGAL-OKF/0.2.0-draft` (was
  `J-LEGAL-OKF/0.1.0-draft`). `jori-manifest/*` identifiers are unchanged.
  `LegalNode.from_dict()` reports any other `schema` value as
  `CORPUS_SCHEMA_UNSUPPORTED`, naming the received and expected values, before
  it checks the key set, so `jlegal validate` and `jlegal export-okf` stop on a
  `jori-corpus/v1` corpus with that diagnostic. A bundle exported under the
  prior profile stops in `jlegal validate-okf` with
  `JLEGAL_OKF_MANIFEST_SHAPE`; no dedicated diagnostic was added for that case.
- What changes when the same source is compiled again, kept apart because the
  two are easy to conflate:
  - For every source, `corpus.jsonl` differs in bytes and SHA-256, because
    each line carries the schema string. The manifest's `corpus_sha256`,
    `build_options_sha256`, and `conversion` record change with it, and so
    does any bundle exported from that corpus.
  - Only for a source that contains an empty structural node, that node's
    `version_id` and its `projection.jsonl` entry also change. Other nodes'
    `version_id`s are unchanged, and a source without such a node produces
    the same `version_id`s and the same `projection.jsonl` bytes as before.
- Artifacts produced with `v0.1.0-draft.1` must be regenerated from source:
  their corpora are rejected on read, and their corpus and manifest hashes are
  not reproduced. This project treats deterministic transformation as a
  priority, so this break is stated here rather than left for a consumer to
  discover.
- What this revision does not change: two source spellings with different
  character data keep different identity. `<TableColumn/>` (empty) and
  `<TableColumn> </TableColumn>` (one space) are different XML infosets and
  keep different `version_id`s, as before. The defect removed here is markup
  injected into canonical text, not the difference between those spellings.
  See the profile's "What this revision fixes, and what it does not".

## [0.1.0-draft.1] - 2026-08-18

### Added

- `jlegal --version` and `python -m jlegal_okf --version`, printing the
  Python package version together with the profile version
  (`jlegal-okf <package version> (profile <profile version>)`), and
  `jlegal_okf.__version__`, both read from installed package metadata via
  `importlib.metadata` rather than hardcoded. The package version is never
  written into a compiled artifact; see README.md
  ["Versioning"](README.md#versioning).
- `tests/test_version_contract.py`, which checks that `pyproject.toml`'s
  version literal agrees with installed package metadata and
  `jlegal_okf.__version__`, that `--version` reports both the package and
  profile versions, that the package version never leaks into a compiled
  artifact, and that `tools/check_release_state.py` passes, prints every
  exemption, fails on a planted restatement, fails closed without a git
  baseline, and neither misses this repository's prior restatements nor
  flags the sentences that legitimately name tags and releases.
- `tools/check_release_state.py`, a CI check that scans the tracked tree for
  restatements of whether anything has been tagged or released. `CHANGELOG.md`
  is the single source of truth for that state; before this, four other files
  asserted it in their own words. It lives in `tools/` rather than the test
  suite for two measured reasons: its exemption inventory must reach the
  run's output, and pytest discards a passing test's output; and `MANIFEST.in`
  ships `tests/` into the sdist while pruning `tools/`, so a scan that shells
  out to `git ls-files` would fail with exit status 128 in CI's
  unpacked-sdist run. It fails closed on an unusable git baseline.
- `tools/check_boundary.py`, a CI check that scans the tracked tree for
  private path markers, local absolute paths, credential patterns, and e-mail
  addresses other than the project's own. It complements
  `tools/verify_distribution.py`, which reads built artifacts: until now
  nothing ran automatically against the repository tree itself. It fails
  closed on an unreadable baseline or an undecodable text file. Its built-in
  patterns deliberately name nothing outside this project — a name that is
  private is itself private information — so such patterns are supplied with
  `--extra-patterns FILE` from wherever that knowledge already lives, and a
  malformed, missing, or empty file is an error rather than a quiet reduction
  in coverage. Only the test is exempt from the content scan, because it
  plants a violation for every rule; a test asserts that the checker's own
  sources need no exemption, and the exemption is printed on every run.
- `tools/verify_distribution.py --extra-patterns FILE`, applying the same
  fail-closed external `label = regex` format to every sdist and wheel member
  path. Private consumers can therefore audit built archives with identifiers
  that do not belong in this public repository; missing, empty, malformed, or
  invalid pattern files stop verification.
- `tools/check_dco.py`, a CI check that requires a `Signed-off-by` trailer
  matching the author or committer on every non-merge commit a pull request
  proposes. `CONTRIBUTING.md` and `GOVERNANCE.md` already required the DCO;
  nothing enforced it. The check runs over the pull request's `base..head`
  range, so this repository's own first two commits — which carry no sign-off
  and cannot be rewritten without discarding the audited single-commit
  history — are out of range by design rather than by exemption. The commit
  that added this check is the second of those two.
- The canonical `jori-corpus/v1` model, with deterministic corpus, node, and
  hash identifiers.
- `jori-manifest/v5`, with hash-covered `acquisition` and static `conversion`
  records, plus a `converted_at` conversion-history timestamp in the same
  canonical UTC `Z`-suffixed form as `acquisition.retrieved_at`.
  `converted_at` is deliberately excluded from `build_options_sha256` (it is
  set directly on the assembled manifest, never passed into the function
  that builds that hash's input), so compiling the same source bytes at two
  different wall-clock times still reaches byte-identical `corpus_sha256`,
  `crosswalk_sha256`, `projection_sha256`, and `build_options_sha256`; only
  `converted_at`, and therefore `manifest.json`'s raw bytes, may differ. The
  same three records (`acquisition`, `conversion`, `converted_at`) are
  copied to the `jlegal` extension in source and derived bundle frontmatter
  as sibling keys and checked by bundle validation. **Breaking**: renamed
  from `jori-manifest/v4`; since no release preceded this change, there is
  no migration path to document.
- An optional rights area recording `source_license`, `bundle_license`,
  `redistribution_allowed`, and `commercial_use_allowed`, written only from
  an explicit caller assertion (`jlegal compile --rights <file.json>`, or
  `rights=` on `compile_corpus`/`compile_adaptation`) and never inferred from
  the source, the API response, or the adapter. An assertion changes the
  manifest schema to `jori-manifest/v6` (v5 plus `rights`) and an exported
  bundle to `jlegal-okf-bundle/v2` (v1 plus `rights`); **a compilation that
  asserts nothing keeps producing v5 and v1 byte for byte**, so digests
  recorded before this area existed remain reproducible. Malformed
  assertions fail closed (`RIGHTS_SHAPE`, `RIGHTS_VALUES`, `RIGHTS_EMPTY`),
  as does asserting rights for a generic `json`/`xml`/`html` compilation
  (`RIGHTS_PROFILE_REQUIRED`). An asserted area is part of
  `build_options_sha256`, and `validate_okf` requires a bundle's area to
  match its canonical manifest's in both directions
  (`JLEGAL_OKF_RIGHTS_MISMATCH`). The recorded values are opaque labels: no
  licence identifier is resolved, and no permission is derived from one.
- `jlegal validate-okf --verify-source` and `validate_okf(bundle,
  verify_source=True)`, an optional standalone re-verification on top of
  the default hash-agreement check: it re-converts a bundle's embedded
  `references/source.xml` with the declared adapter and build recipe
  (reusing `verify_manifest(..., verify_inputs=True)`) and byte-compares the
  result against `canonical/corpus.jsonl`, `crosswalk.jsonl`, and
  `projection.jsonl`. The default `validate_okf` only confirms that a
  bundle's declared hashes agree with each other and with its own files; it
  does not prove the canonical corpus was actually produced by converting
  the embedded source. Only the single-source `references/source.xml` embed
  path supports this; a bundle using the multi-source
  `source-reference.json` ledger (which no adapter in this profile
  currently produces) fails closed with
  `JLEGAL_OKF_VERIFY_SOURCE_UNSUPPORTED` rather than silently skipping the
  check. The result dict gains a `source_reverified` key reflecting whether
  this check ran.
- `compile_adaptation`/`compile_corpus` now reject a malformed explicit
  `converted_at` (any value that does not round-trip through
  `_canonical_utc_timestamp`, including a non-`Z`-suffixed ISO string or a
  non-string) at compile time, with `ACQUISITION_CONVERTED_AT`, before any
  artifact is staged to disk — matching how `acquisition` is already
  validated by `_egov_acquisition` at the same point. Previously an invalid
  `converted_at` was written straight into `manifest.json` and only
  surfaced later, as `MANIFEST_ACQUISITION`, the next time that manifest was
  verified. `converted_at=None` (the default, meaning "generate now") is
  unaffected and still succeeds.
- Stable, aggregate validator diagnostics for identity, hierarchy, ordering,
  parent relations, temporal overlap, and crosswalk integrity. The profile's
  four-layer map (syntax, structure, source fidelity, semantic and temporal
  relations) organizes these codes as policy; diagnostics do not yet carry a
  machine-readable layer, and layer coverage is not complete. Source-byte
  fidelity is checked separately by `validate --verify-inputs` and
  `validate-okf`.
- Generic JSON, XML, and XHTML adapters. The `xml` and `html` adapters are
  mapping-driven and require a mapping; the `json` adapter reads a structured
  node tree directly and rejects a mapping.
- Saved e-Gov national-law XML conversion via the `egov_xml` adapter.
- `jlegal validate-source`, an optional pre-compilation e-Gov XML admission
  gate. It writes a deterministic `jlegal-egov-admission/v1` report when
  requested and validates receipt provenance with the same contract used by
  compile. The `egov_xml` adapter always runs the shared admission function,
  which rejects non-regular, empty, oversized (over 64 MiB), DTD/entity,
  malformed, API-error, ambiguous-ID, missing-body, unsupported, and
  structurally empty inputs before compilation creates an output directory.
- An explicit `fetch` helper that writes a `jlegal-egov-acquisition/v1`
  receipt.
- Deterministic export of a verified e-Gov corpus into an OKF v0.2-shaped
  bundle (`jlegal-okf-bundle/v1`), plus an offline validator for that bundle.
  The validator checks this project's bundle shape, canonical links, and
  hashes; it is not a conformance test against the Open Knowledge Format v0.2
  specification.
- The `jlegal` CLI, with subcommands `validate-source`, `compile`, `validate`,
  `fetch`, `export-okf`, and `validate-okf`.
- Offline synthetic e-Gov fixtures, including
  `examples/synthetic_egov_law.xml`, with regression tests that compile,
  validate, export, and validate them without a network request.
- An entirely invented structure-matrix fixture at
  `examples/fixtures/synthetic_egov_structure_matrix.xml` and its fixed
  `jlegal-synthetic-golden/v1` regression data, validated against the current
  official e-Gov XML Schema and covering source-preserving structural cases
  such as gaps, deletion markers, branches, appendices, tables, supplementary
  provisions, and amendment provisions. Appendix identity retains the source
  XML tag when schema-valid appendices share a number under one parent (rule
  `JLEGAL-NORM-5`, `docs/normalization-rules.md`).
- Content-addressed `source.uri` (`jlegal:source:sha256:<hex>`) in place of a
  local `file://` path, so compiling the same bytes with the same
  `corpus_id` from two different directories reaches byte-identical
  `corpus.jsonl`, `crosswalk.jsonl`, `projection.jsonl`, and `manifest.json`.
  This requires the same explicit `corpus_id`: `jlegal compile` without
  `--corpus-id` still defaults it to the input file's stem (`cli.py`), which
  is chosen by the caller and is not part of `source.uri`; two different
  file names still produce two different `manifest.json` files even for
  identical bytes. **Breaking**: every identifier
  derived from `source.uri` changes, including `version_id`, `corpus_sha256`,
  `projection_sha256`, `build_options_sha256`, and
  `attributes.build_provenance_sha256`. Since no release preceded this
  change, there is no migration path to document. `acquisition.source_url`
  is unaffected; it still carries the real e-Gov retrieval URL.
- `verify_manifest(..., source=...)` and `jlegal validate --source`, for
  replaying a manifest's declared recipe against an explicitly supplied file.
  `--verify-inputs` without `--source` fails closed with
  `MANIFEST_REPLAY_SOURCE_REQUIRED` rather than guessing a path from the
  (now logical) `source.uri` or searching the current directory. A supplied
  file that does not hash to the declared `source` input fails closed with
  `MANIFEST_REPLAY_SOURCE_MISMATCH`.
- `export_okf(..., source=...)` and `jlegal export-okf --source`, required
  for the single-source corpus every `egov_xml` compilation produces, so the
  bundle still embeds the immutable `references/source.xml` snapshot instead
  of only a hash pointer. `source.uri` cannot be resolved to a path, so
  export fails closed with `JLEGAL_OKF_SOURCE_REQUIRED` when `--source` is
  omitted, and with `JLEGAL_OKF_SOURCE_MISMATCH` when the supplied file does
  not hash to the corpus's declared source. The `source-reference.json` hash
  ledger is reserved for a genuinely multi-source corpus.
- `verify_manifest`'s input-syntax check now also rejects a `source`/mapping
  entry whose `sha256` field disagrees with the hex embedded in its own
  content-addressed `uri`, not just a malformed `uri`.
- `egov_xml_adapter`'s text rendering is now content-model aware
  (`_STRUCTURAL_TAGS` in `egov.py`) instead of blanket-stripping every node's
  text. Byte preservation (source layer) and character-level preservation
  (canonical layer, `LegalNode.text`) are now defined and verified as two
  separate contracts; see the profile's new "Preservation levels" section
  (rules `JLEGAL-BYTE-PRESERVE-1`, `JLEGAL-TEXT-PRESERVE-1`,
  `JLEGAL-DISPLAY-TRIM-1`). The "whitespace" a structural element's own
  formatting text/tail may now have elided is exactly XML 1.0's `S`
  production (space/tab/CR/LF), never Python's Unicode-aware `str.strip()`,
  so a leading/trailing full-width space (U+3000) or other Unicode space
  that is source text is never dropped by that elision, including between
  sibling elements such as two `<Sentence>` children of a
  `<ParagraphSentence>`. **Breaking**: `LegalNode.text` no longer drops a
  leading/trailing full-width space (U+3000) or other non-XML-whitespace
  character that was previously stripped from the outermost text of a node,
  and no longer carries XML pretty-printing indentation/newlines between
  child elements of a structural tag. Because `text` feeds `version_id`,
  every affected node's `version_id` changes. The structural-tag set
  excludes `TableHeaderColumn` (mixed content in the e-Gov schema, so its own
  text is character data) and includes the un-numbered `SubitemSentence` and
  `List`/`Sublist{1..10}`/`Sublist{1..10}Sentence` wrappers alongside their
  already-included numbered `Subitem{1..10}Sentence` counterparts, so
  identical content produces identical text regardless of which recognised
  spelling of the same element-only wrapper shape the source uses.
  `_plain_text` (used for `heading`, `label`, titles, the envelope `law_id`,
  `LawNum`/`source_metadata["law_number"]`, the envelope promulgation date,
  the API error code, and number parsing) keeps producing character data
  only, exactly as `element.itertext()` did before — an inline element such
  as Ruby still contributes only its own text there, never an XML snippet —
  now built on the same content-model-aware, XML-`S`-production-only
  formatting-whitespace elision as `LegalNode.text`, and would elide such
  indentation if a structural wrapper were ever used as a title/caption
  source, then trimmed as before. No `_plain_text` call site currently
  reaches that elision at its top level, and display and comparison field
  values are unchanged for every schema-shaped input. The empty-text fallback is unchanged: a structural node
  with no character data of its own still carries that element's own XML
  serialization as `text` rather than an empty string, because the model's
  existing non-empty-text invariant (`NODE_TEXT_EMPTY`) rejects `text == ""`;
  see the profile's "Known limitation" note in "Preservation levels" for why
  this source/canonical conflation is retained rather than resolved here, and
  for why a content-free node that was pretty-printed keeps its layout
  whitespace instead of reaching that fallback.
  Since no release preceded this change, there is no migration path to
  document.
- `DIAGNOSTIC_LAYERS` in `validation.py`, mapping every one of
  `collect_diagnostics()`'s 36 diagnostic codes to one of the four validator
  layers (syntax, structure, source fidelity, semantic and temporal
  relations) already named in the profile's "Provenance, normalization, and
  validation policy" section. `Diagnostic.to_dict()` now includes a
  `"layer"` key alongside the existing `code`/`subject`/`detail` keys — an
  additive output-shape change, not a removal or rename of any existing
  key. See `docs/validator-layers.md` for the full code-to-layer map and
  the classification principle behind it.
- `jlegal validate --diagnostics-json`, printing the full diagnostic list
  (`code`, `subject`, `detail`, `layer`) as a JSON array on success or
  failure of `validate_corpus()`, exiting 2 if the array is non-empty. This
  covers only `validate_corpus()`'s diagnostics: a `verify_manifest()`
  failure (a tampered or inconsistent `corpus.jsonl`/`manifest.json`/
  `crosswalk.jsonl`) runs first and still raises a plain-text message on
  stderr, not a JSON array, regardless of this flag. Its exit code follows
  the CLI's general error mapping: manifest tamper/provenance failures
  (for example `MANIFEST_CORPUS_TAMPERED`) exit 3, while manifest
  schema/type failures (for example `MANIFEST_JSON`) exit 2. The
  default `jlegal validate` output (`{"valid": true, "nodes": N}` on
  success, a plain-text `ValidationError` message on stderr with exit code
  2 on failure) is unchanged when this flag is omitted.
- Continuous integration (`.github/workflows/ci.yml`), running on every push
  and pull request to `main`: a `tests` job across Python 3.10, 3.11, 3.12,
  and 3.13; a `cli-e2e` job that runs the README's offline synthetic example
  and then compiles the same fixture twice into separate directories and
  compares `corpus.jsonl`, `crosswalk.jsonl`, and `projection.jsonl` byte for
  byte; and a `package-distribution` job that builds the sdist and wheel and
  checks their contents against an allowlist derived from the Git-tracked
  public files (`tools/verify_distribution.py`).

### Changed

- Clarified that this project tracks four independent version systems
  (profile, git tag, Python package, wire schema id) rather than one; see
  README.md ["Versioning"](README.md#versioning) and the versioning note at
  the top of this file. `pyproject.toml`'s package version moved from
  `0.1.0.dev0` to `0.1.0.dev1`; this changes no hash-covered value.
- Made `CHANGELOG.md` the single place that states whether anything has been
  tagged or released. `GOVERNANCE.md`, `SECURITY.md`, `okf/project.md`, and
  `docs/normalization-rules.md` previously restated that release state in
  their own words, so cutting a tag would have made some of them false while
  the others stayed current; each now either points to this file or is phrased
  in the permanent past tense ("since no release preceded this change").
  `tools/check_release_state.py`, run in CI's `boundary` job, scans the
  tracked tree for that class of assertion. It matches a fixed set of English
  and Japanese phrasings of the negated-existence claim, so a paraphrase
  outside that set can still pass; it is a ratchet against the phrasings this
  project has written, not a semantic judge. It exempts `CHANGELOG.md`, its
  own source, `tests/test_version_contract.py`, and
  `docs/oss-release/tag-and-release-runbook-2026-08-16.md` (which quotes the
  sentence it instructs the reader to delete), plus the dated append-only
  `okf/log.md` — whose whole-file exemption means a future log entry
  restating release state is not scanned. Every exemption and that residual
  gap are printed on every run, passing or failing.
- `NOTICE` and `ARCHITECTURE_BOUNDARY.md` now enumerate every place the
  `JORI Engine` name is recorded. Both previously named two — package metadata
  and a manifest's `conversion` record — which a reader would take as the
  whole list. Compiling and exporting the synthetic fixture and scanning the
  output shows two more categories: the schema identifiers — `jori-corpus/v1`,
  `jori-manifest/v5`, and `jori-projection/v1` in that run, plus
  `jori-manifest/v3` on the generic-adapter path and `jori-manifest/v6` when a
  rights area is asserted — and the `Canonical JORI corpus` resource title in
  an exported bundle's `derived/` and `source/` documents. The omitted sites
  are the ones
  that matter most: schema strings are part of the compatibility contract, so
  the name is load-bearing rather than decorative. Nothing about the name's
  use changed; what the two documents claim about it did.
- `docs/licensing-and-attribution.md` now records the answers to the four
  questions CC BY 4.0 would depend on — covered scope, third-party material,
  existing attributions, and rights holder — instead of stating that they
  "have not been confirmed". They were examined and each has an answer; the
  reason CC BY 4.0 is not applied to the profile is that adopting it is a
  maintainer decision not taken for v0.1, not that the groundwork is missing.

### Known limitations

- `tools/check_release_state.py` matches a fixed pattern set, not meaning. It
  covers the phrasings this repository has carried and a range of plausible
  paraphrases in English and Japanese, all pinned in
  `tests/test_version_contract.py`; a phrasing outside that set passes. Its
  whole-file exemption for the append-only `okf/log.md` is likewise a real
  gap, printed on every run.
- This is a draft profile (`0.1.0-draft`), not a release.
- Input is limited to e-Gov national-law XML; nothing is inferred from a
  title or file name.
- `NewProvision` is rejected with
  `EGOV_XML_UNSUPPORTED_STRUCTURE:NewProvision` rather than flattened.
- A saved XML compiled without an acquisition receipt keeps `source_url` and
  `retrieved_at` null, and never infers them from a file timestamp.
- An acquisition receipt's `rights` field is always null; a non-null value in
  a receipt is rejected, because e-Gov API delivery is not a rights
  assertion. Licensing facts go in the separate, optional rights area
  instead, and what that area records is the caller's claim, not a fact this
  project verified.
- `jori-manifest/v3` is what `compile` writes for the generic `json`, `xml`,
  and `html` adapters. It carries no `acquisition`, `conversion`, or
  `converted_at` record and therefore cannot be exported as a v0.1 bundle;
  only an `egov_xml` compilation produces `jori-manifest/v5`, or
  `jori-manifest/v6` when it also asserts a rights area.
- `validate_okf`'s default (no `verify_source`) check only confirms a
  bundle's declared hashes agree with each other and with its own files. It
  does not, by itself, prove the canonical corpus was actually produced by
  converting the embedded `references/source.xml`; that requires the
  optional `verify_source=True` / `--verify-source` re-derivation.
- The four validator layers are a policy map. There is no cross-reference
  resolution between provisions.
- `--verify-inputs` no longer re-reads an external `xml`/`html` mapping file's
  bytes from disk. The mapping that replay actually re-executes is always the
  normalized mapping already embedded in the manifest's
  `build_recipe.mapping`, which `build_options_sha256` covers; editing the
  external mapping file on disk after `compile` is not detected. The
  `sha256` recorded for a `mapping`-role entry in `inputs[]` is the original
  file's bytes hash at compile time; it cannot be re-checked from the
  manifest alone, since `source.uri`/mapping `uri` are logical identifiers,
  not resolvable paths.
- `jlegal compile` without `--corpus-id` (and without `--law-id`) defaults
  `corpus_id` to the input file's stem (`Path(input_path).stem`, `cli.py`).
  `corpus_id` is part of `manifest.json`, so compiling identical bytes under
  two different file names still produces two different `manifest.json`
  files; path-independence applies to identical bytes compiled under the
  same explicit `corpus_id`, not to the file name.
- `verify_manifest`'s `MANIFEST_INPUT_URI_CONFLICT` check is unreachable for
  any manifest that already passes input-role uniqueness and the
  uri-embedded-hex/`sha256` consistency check added above: those two
  invariants already guarantee that two `inputs[]` entries can share a `uri`
  only if their `sha256` also agrees. The check is kept as a second,
  currently-redundant line of defense rather than removed.
- A structural `egov_xml` node with no character data of its own (for
  example, an empty appendix-table cell written as `<TableColumn/>`) carries
  that element's own XML serialization as `text` rather than an empty
  string, because the canonical model's non-empty-text invariant
  (`NODE_TEXT_EMPTY`) rejects `text == ""`. This is a known source/canonical
  conflation; resolving it — for example, by relaxing that invariant or
  introducing an explicit null/empty representation — requires a separate
  reviewed change. The substitution is keyed on the rendered text being
  empty, so the same empty cell written across two lines renders as its
  indentation, keeps that whitespace, and never reaches the substitution;
  the two spellings therefore disagree and their `version_id`s differ.
  `TableHeaderColumn` text is layout-dependent for a related reason — it is
  excluded from the structural set so that mixed-content whitespace is never
  lost. More generally, whitespace inside any element outside that set is
  preserved verbatim, so re-indenting a source document can change a node's
  `version_id` even when the node carries character data.
- The synthetic fixture exercises only a small part of the reviewed
  hierarchy.
- The project excludes LLM execution, audition, enrichment, OCR, municipal
  ordinances, case law, and legal interpretation.

[Unreleased]: https://github.com/j-legal-okf/J-LEGAL-OKF/compare/v0.1.0-draft.1...main
[0.1.0-draft.1]: https://github.com/j-legal-okf/J-LEGAL-OKF/releases/tag/v0.1.0-draft.1
