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
    last_modified: 2026-12-08
    sha256: "237fe2349c30fe861c9e484dd95dafccca089bdca19016e196924696064cd14b"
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
    last_modified: 2026-12-08
    sha256: "1f14def414bc0f675b8c644e589387c821f186de100888ae10f7a491d358a48b"
  - resource: ../docs/oss-release/scope-inventory.md
    title: Public scope inventory
    last_modified: 2026-10-09
    sha256: "7692366dd550b026f98699eb1c924d87624a46265381a0abba334051a0c7ec67"
  - resource: ../CHANGELOG.md
    title: CHANGELOG.md
    last_modified: 2026-12-08
    sha256: "2cd4048843c749cd71d299e13f9e788ce80eca788d7e3fa98f650575d0f254f5"
generated:
  by: anthropic/claude-opus-5-5
  at: 2026-12-08T22:00:00+09:00
verified: []
stale_after: 2027-03-08
---

# 現在地

公開候補の README、規範プロファイル、アーキテクチャ境界、scope inventory が、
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
検証診断、OKF v0.2-shaped exportを第三者が再現・検証できることである。

# スコープ境界

公開コアに含めるもの:

- `jori-corpus/v3` の正準モデル、決定論的ID・hash・manifest処理、crosswalkのシリアライズ、retrieval projection
- validator診断、generic JSON/XML/XHTML adapter
- 保存済みe-Gov国法令XMLの変換と明示的なfetch helper
- OKF v0.2-shaped export/validation
- 定義語と条文参照の派生索引（`derived/relations.json`）。固定の規則で原典XMLから抽出し、規則はまだ暫定
- 公開コアの成果物を参照実装から独立に検査する適合性検査（公式OKF仕様への適合は主張しない）と、データを取得しないオフラインの計測コマンド
- `jlegal` CLI、合成fixture、offline回帰テスト

公開コアに含めないもの:

- LLM実行、audition、enrichment、provider統合
- OCR、自治体条例、判例、法解釈・法的助言
- Akoma Ntoso出力、検索用のindex/search/evaluation（派生索引 `derived/relations.json` は検索の実装ではなく、含めるものに入る）、benchmark corpus
- 実法令スナップショット、非公開資料、運用設定、秘密値

J-LEGAL-OKFは非公式のプロジェクトであり、政府・e-Gov・OKFの公式承認、法的助言、
法的正確性の保証を主張しない。

# 全体の形

公開入力をadapterで読み込み、正準モデルへ決定論的に変換する。corpusとmanifestは
入力hash・構造・変換証跡を保持し、validatorは安定した診断として不正な入力を
fail-closedで報告する。exporterはsource、canonical、derivedの層を分離した
OKF v0.2-shaped bundleを生成する。

バンドルは原典XMLを同梱し、derived層に定義語と条文参照の索引を持つ。索引の各記録は
正準ノードと原典上の位置に結び付き、validatorは同梱の原典から索引を作り直して一致を
確かめる。索引は固定の規則による抽出であって法解釈ではなく、他法令の引用が
どの法令・どの版を指すかは決めない。抽出規則は確定前の暫定版で、確定時には暫定版の
索引を受け付けなくする予定であり、そうなれば索引の作り直しが要る
（[規範プロファイルの Ruleset](../docs/jlegal-okf-profile-0.4.0-draft.md#ruleset)）。

`jori-corpus/v3` をはじめとする `jori-*` スキーマ識別子は互換契約の一部であり、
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
| 規範プロファイル（0.4.0-draft。0.3.0-draft と、それが引き継ぐ 0.2.0-draft の規範を取り込む） | [docs/jlegal-okf-profile-0.4.0-draft.md](../docs/jlegal-okf-profile-0.4.0-draft.md) |
| 公開／非公開の判定原則 | [ARCHITECTURE_BOUNDARY.md](../ARCHITECTURE_BOUNDARY.md) |
| 移植対象と除外対象 | [docs/oss-release/scope-inventory.md](../docs/oss-release/scope-inventory.md) |
| 変更履歴 | [CHANGELOG.md](../CHANGELOG.md) |

このバンドルは進捗、タスク、実行ログ、数値実績を管理しない。

# 関連

公開コアの仕様・コード・fixture・回帰テストは、このリポジトリを正本とする。
非公開入力、個別設定、秘密、個人情報は公開OKFの対象に含めない。
