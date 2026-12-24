---
type: Project
title: J-LEGAL-OKF / JORI Engine
description: Source-preserving Japanese national-law knowledge tooling with JORI Engine as the public reference implementation.
resource: https://github.com/j-legal-okf/J-LEGAL-OKF
tags: [jlegal-okf, japanese-law, source-preservation, public-core]
status: draft
sources:
  - resource: ../README.md
    title: README.md
    last_modified: 2026-12-22
    sha256: "b6ccdd4c2bee463127f7cb2fc47cdfe82916103b7358396f2c3100ea023a4616"
  - resource: ../ARCHITECTURE_BOUNDARY.md
    title: ARCHITECTURE_BOUNDARY.md
    last_modified: 2026-10-09
    sha256: "95dccd8aff606c991e57cc47154a0fe32fdac230d1ade95532ece17bd1d6e34c"
  - resource: ../docs/jlegal-okf-profile-0.2.0-draft.md
    title: J-LEGAL-OKF Profile 0.2.0-draft
    last_modified: 2026-10-09
    sha256: "de602a7f68995771c693d58002c4266d712fb0066b0de0b753621891132454bd"
  - resource: ../docs/jlegal-okf-profile-0.3.0-draft.md
    title: J-LEGAL-OKF Profile 0.3.0-draft
    last_modified: 2026-10-09
    sha256: "2605f1d017be3bd4505c06849c85dfbf4b38195c29fc424318e3e4f1bbe4cc45"
  - resource: ../docs/jlegal-okf-profile-0.4.0-draft.md
    title: J-LEGAL-OKF Profile 0.4.0-draft
    last_modified: 2026-12-15
    sha256: "6efadf1e2b3f858be60e4a9fcb6dcda17476ed409eb120f12537d4f489381e36"
  - resource: ../docs/jlegal-okf-profile-0.5.0-draft.md
    title: J-LEGAL-OKF Profile 0.5.0-draft
    last_modified: 2026-12-15
    sha256: "f59eb1d783e42c05e7ae5dcbf697a02a569e0592e736f18346e479f9cc566a0b"
  - resource: ../docs/jlegal-okf-profile-0.6.0-draft.md
    title: J-LEGAL-OKF Profile 0.6.0-draft
    last_modified: 2026-12-22
    sha256: "0c57bfccfa9ed2c48b9beafc37243f7cf6f45c95f1fa5ee59b69ea6fc8b1b354"
  - resource: ../docs/oss-release/scope-inventory.md
    title: Public scope inventory
    last_modified: 2026-12-22
    sha256: "77af7992e7e76d185c93d5910364489d9285dff2a8e2be2b1c9381054085bec5"
  - resource: ../CHANGELOG.md
    title: CHANGELOG.md
    last_modified: 2026-12-23
    sha256: "88731e601f6139569e8c068bb1b3a163a4e1d12dd84ec04995053cad04063255"
generated:
  by: anthropic/claude-opus-5-6
  at: 2026-12-23T20:50:00+09:00
verified: []
stale_after: 2027-03-08
---

# 現在地

このリポジトリの README、規範プロファイル、アーキテクチャ境界、scope inventory が、
J-LEGAL-OKF の公開コア契約と除外範囲を定義する。本バンドルはその概要だけを保持し、
実装仕様・手順・進捗を複製しない。タグ付け・リリースの有無という状態は
[CHANGELOG.md](../CHANGELOG.md) だけが記録する正本であり、本バンドルはそれを
再掲しない。

# 何のためにあるか

J-LEGAL-OKF は、日本の国法令に対して、原典を保持し、構造と出典を追跡でき、
同じ入力から同じ正準成果物を再生成できる知識ツールの公開ドラフト・コアである。
JORI Engine はこの公開コアの参照実装であり、`jlegal_okf` パッケージと `jlegal` CLI
を提供する。

成功条件は、公開された入力・仕様・コード・合成fixtureだけで、正準コーパス、manifest、
検証診断、OKF v0.3形式の法令バンドルを第三者が再現・検証できることである。

# スコープ境界

公開コアに含めるもの

- 保存済みのe-Gov国法令XMLから `jori-corpus/v4` への変換と、明示的に呼び出す取得コマンド `jlegal fetch`
- 汎用のJSON・XML・XHTMLから `jori-corpus/v3` への変換
- 両形式に共通する決定論的ID・hash・manifest処理、crosswalkのシリアライズ、retrieval projection、validator診断
- 検証済みのe-Govコーパスに限った、OKF v0.3に対応したバンドルの出力と検証
- 定義語と条文参照の派生索引（`derived/relations.json`）。固定の規則で原典XMLから抽出し、規則はまだ暫定
- 公開コアの成果物を参照実装から独立に検査する適合性検査（公式OKF仕様への適合は主張しない）と、データを取得しないオフラインの計測コマンド
- `jlegal` CLI、合成fixture、offline回帰テスト

公開コアの対象外

- LLM実行、audition、enrichment、provider統合
- 図の取得、OCR、自治体条例、判例、法解釈・法的助言
- Akoma Ntoso出力、検索用のindex/search/evaluation（派生索引 `derived/relations.json` は検索の実装ではなく、含めるものに入る）、benchmark corpus
- 実法令スナップショット、非公開資料、運用設定、秘密値

J-LEGAL-OKFは非公式のプロジェクトであり、政府・e-Gov・OKFの公式承認、法的助言、
法的正確性の保証を主張しない。

# 全体の形

公開入力をadapterで読み込み、正準モデルへ決定論的に変換する。corpusとmanifestは
入力hash・構造・変換証跡を保持し、validatorは安定した診断として不正な入力を
fail-closedで報告する。exporterはsource、canonical、derivedの層を分離した
OKF v0.3形式の法令バンドルを生成する。

この開発版では、附則の条にある項のうち、規範が認める箇条書き（`List`）を含む項に、
階層・列・文の境界を `@lists-v1` として記録する。付録の様式（`AppdxStyle`）には、
`Style` 直下の図ごとに、その `Style` 内での位置と参照値を `@figures-v1` として記録する。
参照先は開かず、図を取得しない。

通常の検証では、ファイル間で整合していると、境界や図参照の誤り・欠落を見逃すことがある。
原典XMLとの一致は、コーパスなら `jlegal validate` の `--verify-inputs --source`、
バンドルなら `jlegal validate-okf` の `--verify-source` で再変換してバイト単位で照合する。
[再照合の手順](../README.md#offline-list-and-figure-example)で確認できるのは変換結果の一致までで、
原典の真正性や法的正確性は保証しない。旧版の再現には当時の検証器を使い、
この開発版へ移行するときは原典XMLからコーパスとバンドルを作り直す。

バンドルには原典XMLを同梱する。通常のバンドル検証でも、定義語と条文参照の派生索引は
同梱の原典と正準ノードから作り直し、一致を確かめる。索引の各記録は正準ノードと原典上の
位置に結び付く。附則の箇条書き、付録の本文、図の参照値は抽出対象外である。
索引は法解釈を行わず、他法令の引用がどの法令・どの版を指すかは決めない。
0.6.0-draft は [0.4.0-draft の Ruleset](../docs/jlegal-okf-profile-0.4.0-draft.md#ruleset)
の暫定規則 `1-dev` を引き継ぐ。規則の確定時には暫定版の索引を受け付けなくする予定で、
その場合は原典XMLから索引を作り直す必要がある。

`jori-corpus/v4` をはじめとする `jori-*` スキーマ識別子は互換契約の一部であり、
改名は編集ではなく破壊的変更である。`JORI Engine` の名称が記録される場所は
[NOTICE](../NOTICE) が列挙し、実装・フォーマット識別子としての使用に留めて商標・
ブランドの主張はしない（[ARCHITECTURE_BOUNDARY.md](../ARCHITECTURE_BOUNDARY.md) の Naming）。

権利情報は取得経路から推定しない。e-Gov APIの受領証は `rights: null` を持ち、
権利表明は `jlegal compile --rights` で明示的に宣言した場合だけ記録される
（[README.md](../README.md)）。

公開コアは公開された仕様、コード、合成fixtureだけで検証できることを境界原則とする。
取得済みデータの再配布、利用者固有の設定、非決定的なモデル出力、運用情報、および
取得済みコーパスや顧客資料に由来する評価データは公開コアの対象外である。評価であること
自体は非公開の理由にならず、合成fixtureと固定期待値による決定論的な評価は他の成果物と
同じ基準で判断する。

# 流動情報の在り処

| 知りたいこと | 正本 |
|---|---|
| 公開コアの利用手順とoffline例 | [README.md](../README.md) |
| 開発版の規範プロファイルと、0.5.0-draft 以前から引き継ぐ規定の範囲 | [0.6.0-draft](../docs/jlegal-okf-profile-0.6.0-draft.md) |
| 公開／非公開の判定原則 | [ARCHITECTURE_BOUNDARY.md](../ARCHITECTURE_BOUNDARY.md) |
| 移植対象と除外対象 | [docs/oss-release/scope-inventory.md](../docs/oss-release/scope-inventory.md) |
| 変更履歴 | [CHANGELOG.md](../CHANGELOG.md) |

このバンドルは進捗、タスク、実行ログ、数値実績を管理しない。

# 関連

公開コアの仕様・コード・fixture・回帰テストは、このリポジトリを正本とする。
非公開入力、個別設定、秘密、個人情報は公開OKFの対象に含めない。
