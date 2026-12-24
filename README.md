# J-LEGAL-OKF

`J-LEGAL-OKF` is a draft public profile and reference core for reproducible,
source-preserving Japanese national-law knowledge bundles. Its Python package
is `jlegal_okf`, its CLI is `jlegal`, and its reference implementation is
`JORI Engine`.

We are testing how well OKF preserves Japanese legal sources as the
specification evolves. We expect broader use for searching and sharing
legislation to become practical once the format settles and we have verified
compatibility across versions.

## 日本語概要

J-LEGAL-OKFは、日本の国法令を対象に、原典を保持しながら再現可能な知識バンドルを作るためのドラフト公開プロファイルと参照コアです。非公式のプロジェクトであり、e-Gov等の公的承認を示すものではなく、法的助言・法令解釈・正確性の保証を提供しません。

### 研究段階と今後の見通し

Open Knowledge Format（OKF）は、[v0.3の仕様](https://github.com/open-knowledge-format/open-knowledge-format/blob/527e81aff55992be21507e97004286789126f88c/SPEC.md)が公開され、改訂が続いています。このため、本プロジェクトも現在は研究・検証段階にあります。今後、OKFの仕様がある程度安定し、バージョン間の互換性について検証が進めば、法令情報の検索や共有に本格的に活用できるようになると考えています。

## 採用している規範とデータ形式

[オフラインの実行例](#offline-synthetic-example)で、合成XMLからバンドルを作成し、原典と照合できます。v0.2のバンドルを移行する場合は、元のXMLと変換条件を使って再コンパイルし、新しいディレクトリに出力してください。

この開発版の規範プロファイル（0.6.0-draft）はe-Govの法令標準XMLを入力とし、正準形式に`jori-corpus/v4`、取得・変換証跡に`jori-manifest/v5`（権利情報の明示時はv6）を使います。法令バンドルはOpen Knowledge Format v0.3に対応し、出典と生成時刻を記録します。附則の一部の箇条書きは項に文の範囲を、様式の図は付録に位置と参照値を記録します。図の取得やOCRは行いません。バンドルには、固定の規則で原典から抽出した定義語と条文参照の索引（`derived/relations.json`）が入ります。抽出規則はまだ開発中で、索引は暫定です。合成入力の形式と法令固有の要件を別々に検査します。公式認証や法的な正しさを保証するものではありません。原典忠実性、構造保持、出典追跡可能性、決定論的変換、derived knowledgeの分離を優先し、未レビューの構造を推測・平坦化しないfail-closedの方針です。詳細は[規範プロファイル](docs/jlegal-okf-profile-0.6.0-draft.md)を参照してください。既知の制限とfail-closed挙動の一覧は[`docs/known-limitations.md`](docs/known-limitations.md)にまとめています。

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
[the 0.6.0-draft profile](docs/jlegal-okf-profile-0.6.0-draft.md) and the
earlier sections it incorporates. In brief,
source fidelity, structural preservation, source traceability, deterministic
conversion, and separation of derived knowledge take precedence over generated
readability. v0.1 accepts only e-Gov national-law XML; it keeps source,
canonical, and derived concerns separate and fails closed rather than guessing
or flattening unsupported structure. This version retains UUIDs and diagnostics and exports OKF v0.3; the
profile does not adopt example IDs, diagnostics, or bundle layouts from
external review material.

## Creating an OKF v0.3 bundle

Start with the [offline synthetic example](#offline-synthetic-example).
Run `jlegal --version` and check for profile `J-LEGAL-OKF/0.6.0-draft`.
After export, open `bundle/index.md` to browse the source pages and run
`jlegal validate-okf "$work_dir/bundle" --verify-source` to check the
embedded XML against the canonical records.

To migrate a v0.2 bundle, recompile its original XML with the same acquisition
receipt (if available), mapping, corpus ID, conversion time and rights settings.
Export to a new directory. Keep the old bundle and its matching verifier for
historical checks. See the [migration instructions](docs/jlegal-okf-profile-0.6.0-draft.md#migration).

Profile 0.6.0-draft preserves list boundaries
in `Paragraph` attributes and figure references in `AppdxStyle` attributes.
See the [offline example](#offline-list-and-figure-example) for the exact
recipe and the source verification step.

The bundle retains `derived/relations.json` from profile 0.4.0-draft. Defined
terms and provision references found by fixed rules in the embedded source XML
are bound to canonical nodes and to a position in the source. Validation
rebuilds the index from the source and requires byte equality. The rules are
still provisional (ruleset `1-dev`), and the index is not legal interpretation;
see [known limitations](docs/known-limitations.md#6-relations-index).
[`examples/external_citations/`](examples/external_citations/README.md) shows
how an application can link citations of other laws to bundles it holds.
The complete source-display grammar from 0.3.0-draft still applies. The coordinated tuple is in
[the active profile](docs/jlegal-okf-profile-0.6.0-draft.md#supported-version-tuple).

This initial slice includes canonical corpus IDs and hashes, deterministic
compilation/manifest/projection processing, validation diagnostics, generic
JSON/XML/XHTML adapters, saved e-Gov XML conversion, an explicit e-Gov fetch
helper, and OKF v0.3 export/validation. It is not a complete release.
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
- [`docs/jlegal-okf-profile-0.6.0-draft.md`](docs/jlegal-okf-profile-0.6.0-draft.md)
  — the development profile for lists, figure references and source replay.
- [`docs/known-limitations.md`](docs/known-limitations.md) — consolidated
  known limitations and fail-closed behavior.
- [`docs/okf-v0.3-mapping.md`](docs/okf-v0.3-mapping.md) — OKF v0.3 standard
  key and `x-jlegal-metadata` extension key mapping, and the trust boundary between them.
- [`docs/validator-layers.md`](docs/validator-layers.md) — the validator's
  four layers mapped to every diagnostic code.
- [`docs/measurement.md`](docs/measurement.md) — offline inventory, all-input
  measurement denominators, complete artifact repetition and external judgment status.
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

## Offline list and figure example

The [invented law](examples/conformance/sources/list-style.xml) is a bare
`Law`, so supply the synthetic law ID explicitly. Use the following commands
from an installed checkout of this development version.

```bash
work_dir="$(mktemp -d)"
source_xml=examples/conformance/sources/list-style.xml
jlegal validate-source "$source_xml" --law-id SyntheticSkyLog001
jlegal compile "$source_xml" --adapter egov_xml --law-id SyntheticSkyLog001 --corpus-id synthetic-sky-log --converted-at 2026-08-09T00:00:00Z --out-dir "$work_dir/corpus"
jlegal validate --corpus "$work_dir/corpus/corpus.jsonl" --manifest "$work_dir/corpus/manifest.json" --verify-inputs --source "$source_xml"
jlegal export-okf --corpus "$work_dir/corpus/corpus.jsonl" --manifest "$work_dir/corpus/manifest.json" --out-dir "$work_dir/bundle" --source "$source_xml"
jlegal validate-okf "$work_dir/bundle" --verify-source
```

Find the paragraph's `@lists-v1` and the appendix's `@figures-v1` in
`canonical/corpus.jsonl`. Each is a JSON string inside `attributes`.
Use `version_id` from a projection to open the matching row and
`source/<version_id>.md`. The first sentence range `[6,9]` selects ` 風🌱`
including its leading space. The first two figures share a position and
reference. Treat all references as untrusted data and leave them unresolved.
Ordinary validation can accept a consistent set of files with incorrect
boundaries or references. Keep the source replay steps above to check them
against the XML. See the [attribute definitions](docs/jlegal-okf-profile-0.5.0-draft.md#reserved-attributes).

## Versioning

This project tracks four independent version systems. They change on
different triggers, and a single commit rarely bumps more than one:

| System | Example | Changes when |
|---|---|---|
| Profile / spec | `J-LEGAL-OKF/0.6.0-draft` | the normative profile is revised |
| git tag (SemVer) | `v0.1.0-draft.1` | a release is cut |
| Python package (PEP 440) | `0.1.0.dev1` | a distribution is built |
| wire schema id | `jori-corpus/v4`, `jori-manifest/v5`, `jlegal-okf-bundle/v4`, `jlegal-relations/v1` | an on-wire contract changes |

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
