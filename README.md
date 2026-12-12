# J-LEGAL-OKF

`J-LEGAL-OKF` is a draft public profile and reference core for reproducible,
source-preserving Japanese national-law knowledge bundles. Its Python package
is `jlegal_okf`, its CLI is `jlegal`, and its reference implementation is
`JORI Engine`.

## 日本語概要

J-LEGAL-OKFは、日本の国法令を対象に、原典を保持しながら再現可能な知識バンドルを作るためのドラフト公開プロファイルと参照コアです。非公式のプロジェクトであり、e-Gov等の公的承認を示すものではなく、法的助言・法令解釈・正確性の保証を提供しません。

## 採用している規範とデータ形式

現行の規範プロファイル（0.4.0-draft）はe-Govの法令標準XMLを入力とし、`jori-corpus/v3`を正準形式、`jori-manifest/v5`を取得・変換証跡を含むmanifest、公式Open Knowledge Format v0.2に形を合わせたbundle（OKF v0.2-shaped）を出力投影として採用します。バンドルには、固定の規則で原典から抽出した定義語と条文参照の索引（`derived/relations.json`）が入ります。抽出規則はまだ開発中で、索引は暫定です。同仕様への適合性試験は行っていません。原典忠実性、構造保持、出典追跡可能性、決定論的変換、derived knowledgeの分離を優先し、未レビューの構造を推測・平坦化しないfail-closedの方針です。詳細は[規範プロファイル](docs/jlegal-okf-profile-0.4.0-draft.md)を参照してください。既知の制限とfail-closed挙動の一覧は[`docs/known-limitations.md`](docs/known-limitations.md)にまとめています。

## Akoma Ntosoとの関係

v0.1はAkoma Ntoso / LegalDocML準拠・互換を主張しません。AKN XML、FRBR、AKN Naming Convention、`eId`、`wId`を実装していないため、これらはv0.1の対象外です。法令構造や出典を扱うという概念上の類似は、Akoma Ntosoへの準拠を意味しません。

Its current GitHub repository identity is
[`j-legal-okf/J-LEGAL-OKF`](https://github.com/j-legal-okf/J-LEGAL-OKF).
The local checkout directory remains `j-legal-okf`.

This repository is the canonical home for future changes to the audited
J-LEGAL-OKF public core: the `jlegal_okf` package, `jlegal` CLI, public
specifications, synthetic fixtures, and their regression tests. Private
research repositories consume this core as a dependency; they do not carry
the authoritative public-core implementation forward.

The normative preservation policy is in
[the 0.4.0-draft profile](docs/jlegal-okf-profile-0.4.0-draft.md) and the
0.3.0-draft sections it incorporates. In brief,
source fidelity, structural preservation, source traceability, deterministic
conversion, and separation of derived knowledge take precedence over generated
readability. v0.1 accepts only e-Gov national-law XML; it keeps source,
canonical, and derived concerns separate and fails closed rather than guessing
or flattening unsupported structure. Current UUID identifiers, stable
diagnostics, and the OKF v0.2-shaped export projection are retained; the
profile does not adopt example IDs, diagnostics, or bundle layouts from
external review material.

Profile 0.4.0-draft adds `derived/relations.json` to every bundle: defined
terms and provision references found by fixed rules in the embedded source XML,
each bound to canonical nodes and to a position in the source. Validation
rebuilds the index from the source and requires byte equality. The rules are
still provisional (ruleset `1-dev`), and the index is not legal interpretation;
see [known limitations](docs/known-limitations.md#6-relations-index).
[`examples/external_citations/`](examples/external_citations/README.md) shows
how an application can link citations of other laws to bundles it holds.
Profile 0.3.0-draft's character-data rendering and complete source-display
grammar are unchanged. Old bundles require their historical verifier for
reproduction and recompilation from original XML for new acceptance; schema
strings are not an in-place migration. The coordinated tuple is in
[the active profile](docs/jlegal-okf-profile-0.4.0-draft.md#supported-version-tuple).

This initial slice includes canonical corpus IDs and hashes, deterministic
compilation/manifest/projection processing, validation diagnostics, generic
JSON/XML/XHTML adapters, saved e-Gov XML conversion, an explicit e-Gov fetch
helper, and OKF v0.2-shaped export/validation. It is not a complete release.
Its v0.1 public scope excludes LLM execution and audition, municipal
ordinances, OCR, case law, and legal interpretation.
Generic adapters are implementation utilities; they do not expand the v0.1
profile's accepted source scope beyond e-Gov national-law XML. See
[`docs/known-limitations.md`](docs/known-limitations.md) for the full known
limitations, fail-closed behaviors, and the scope of LLM audition as a
Private overlay responsibility.

The intended transfer boundary and exclusions are recorded in
[the scope inventory](docs/oss-release/scope-inventory.md).

This is an unofficial, non-guaranteed project and must not be treated as an
official service, legal advice, or a warranty of legal accuracy.

For local development, run `python -m pip install -e '.[dev]'`, then
`jlegal --help`.

## Project documents

- [`ARCHITECTURE_BOUNDARY.md`](ARCHITECTURE_BOUNDARY.md) — the public/private
  boundary, by principle.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — scope, fixture rules, and how to
  submit a change.
- [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) — community standards and
  reporting.
- [`SECURITY.md`](SECURITY.md) — vulnerability reporting and scope.
- [`GOVERNANCE.md`](GOVERNANCE.md) — decision-making and release authority.
- [`CHANGELOG.md`](CHANGELOG.md) — notable changes, Keep a Changelog format.
- [`docs/licensing-and-attribution.md`](docs/licensing-and-attribution.md) —
  license, dependency licenses, and fixture provenance.
- [`docs/jlegal-okf-profile-0.4.0-draft.md`](docs/jlegal-okf-profile-0.4.0-draft.md)
  — the normative 0.4.0-draft profile, including the relations index.
- [`docs/known-limitations.md`](docs/known-limitations.md) — consolidated
  known limitations and fail-closed behavior.
- [`docs/okf-v0.2-mapping.md`](docs/okf-v0.2-mapping.md) — OKF v0.2 standard
  key and `jlegal` extension key mapping, and the trust boundary between them.
- [`docs/validator-layers.md`](docs/validator-layers.md) — the validator's
  four layers mapped to every diagnostic code.
- [`docs/measurement.md`](docs/measurement.md) — offline inventory, all-input
  measurement denominators, complete artifact repetition and opt-in pinned
  external-tool judgments.
- [`docs/conformance-suite.md`](docs/conformance-suite.md) — independent
  artifact checks, separated from reference-implementation byte regressions.
- [`docs/normalization-rules.md`](docs/normalization-rules.md) —
  identifier/locator normalization rule catalog.
- [`docs/v0.1-review-answers.md`](docs/v0.1-review-answers.md) — answers to
  the v0.1 implementation review's final review questions, with code/spec/test
  citations.
- [`LICENSE`](LICENSE) — the Apache-2.0 license text.
- [`NOTICE`](NOTICE) — the Apache-2.0 notice.

The maintainer is `okf-works`. Security reports go through the process in
[`SECURITY.md`](SECURITY.md) rather than a public issue.

## e-Gov acquisition provenance

Keep live XML, its receipt, and generated outputs outside this repository. The
receipt is the only accepted source of an API URL and retrieval time; saved XML
without a receipt keeps both fields `null` and compilation never reads file
mtime.

```bash
work_dir="$(mktemp -d)"
jlegal fetch 321CONSTITUTION --output "$work_dir/law.xml" --receipt-out "$work_dir/acquisition.json"
jlegal validate-source "$work_dir/law.xml" --acquisition "$work_dir/acquisition.json" --report "$work_dir/admission.json"
jlegal compile "$work_dir/law.xml" --adapter egov_xml --acquisition "$work_dir/acquisition.json" --corpus-id 321CONSTITUTION --out-dir "$work_dir/corpus"
```

The receipt carries `rights: null`; do not infer a rights claim from e-Gov API
delivery. To record licensing facts about a corpus and the bundle exported
from it, assert them explicitly with `jlegal compile --rights <file.json>`
(`source_license`, `bundle_license`, `redistribution_allowed`,
`commercial_use_allowed`) — see
[the rights metadata contract](docs/jlegal-okf-profile-0.3.0-draft.md#rights-metadata),
incorporated by the active profile.
Compiling without it records no rights area at all.

## Offline synthetic example

[`examples/synthetic_egov_law.xml`](examples/synthetic_egov_law.xml)
is entirely invented, is not downloaded from e-Gov, and must not be used as a
legal source. It exercises the saved-XML path without a network request. From
the repository root of an installed checkout, run the following; only the
outputs are placed in a new temporary directory:

```bash
work_dir="$(mktemp -d)"
jlegal validate-source examples/synthetic_egov_law.xml --report "$work_dir/admission.json"
jlegal compile examples/synthetic_egov_law.xml --adapter egov_xml --corpus-id synthetic-egov-law --out-dir "$work_dir/corpus"
jlegal validate --corpus "$work_dir/corpus/corpus.jsonl" --manifest "$work_dir/corpus/manifest.json" --verify-inputs --source examples/synthetic_egov_law.xml
jlegal export-okf --corpus "$work_dir/corpus/corpus.jsonl" --manifest "$work_dir/corpus/manifest.json" --out-dir "$work_dir/bundle" --source examples/synthetic_egov_law.xml
jlegal validate-okf "$work_dir/bundle" --verify-source
```

Each command emits JSON. The generated canonical corpus and bundle retain the
fixture's source hash; remove the temporary directory when finished.

For byte-identical repeats including manifests and exported concepts, pass a
fixed `compile --converted-at 2026-08-09T00:00:00Z` and the same corpus ID.
The installed `python -m jlegal_okf.assurance` commands measure a frozen local
sample without downloading data; see [the measurement guide](docs/measurement.md).
Synthetic suite results and third-party tool judgments are scoped evidence,
not a claim of full arbitrary-input or official OKF compliance.

## Versioning

This project tracks four independent version systems. They change on
different triggers, and a single commit rarely bumps more than one:

| System | Example | Changes when |
|---|---|---|
| Profile / spec | `J-LEGAL-OKF/0.4.0-draft` | the normative profile is revised |
| git tag (SemVer) | `v0.1.0-draft.1` | a release is cut |
| Python package (PEP 440) | `0.1.0.dev1` | a distribution is built |
| wire schema id | `jori-corpus/v3`, `jori-manifest/v5`, `jlegal-okf-bundle/v3`, `jlegal-relations/v1` | an on-wire contract changes |

`jlegal --version` and `python -m jlegal_okf --version` print the Python
package version together with the profile version, since confusing the two
is the failure mode this table exists to prevent. `jlegal_okf.__version__`
carries the same package version.

The Python package version is never written into a compiled artifact: it is
absent from `manifest.json`'s `conversion` record (which instead carries the
fixed `JORI Engine` / profile pair covered by `build_options_sha256`) and
from every other generated file. Bumping the package version therefore never
changes a recorded digest.

## License

Apache-2.0. Copyright 2026 J-LEGAL-OKF contributors. See
[`LICENSE`](LICENSE), [`NOTICE`](NOTICE), and
[`docs/licensing-and-attribution.md`](docs/licensing-and-attribution.md).
