このプロジェクトの知識バンドル（Open Knowledge Format v0.2）は [`./okf/`](./okf/) にあります。

- 概要・目的・公開範囲 → [`okf/project.md`](./okf/project.md)
- 索引（機械生成） → [`okf/index.md`](./okf/index.md)

作業を始める前に `OKF.md` と `okf/project.md` を読んでください。

このバンドルは、公開コアの目的・スコープ境界・責任範囲を要約する導線です。
進捗・タスク・実行ログの正本ではありません。

この開発版の[規範プロファイル 0.5.0-draft](docs/jlegal-okf-profile-0.5.0-draft.md)では、
e-Govの国法令XMLに `jori-corpus/v4` を使います。汎用のJSON・XML・XHTML変換は
`jori-corpus/v3` を使い、国法令バンドルの出力対象外です。
附則の一部の箇条書きでは構造の境界を、付録の様式では図の位置と参照値を保持し、図は取得しません。
通常の検証だけではこれらの記録と原典XMLの一致を確認できないため、
[原典から再変換して照合する例](README.md#offline-list-and-figure-example)を参照してください。

[利用手順](README.md)、
[セキュリティ](SECURITY.md)、[ライセンス](LICENSE)・[NOTICE](NOTICE)、
[変更履歴](CHANGELOG.md)はリポジトリ直下の各正本を参照してください。
OKF の変更は [`CONTRIBUTING.md`](./CONTRIBUTING.md) のプルリクエスト手順に従い、内容は [`okf/project.md`](./okf/project.md) が定めるスコープ境界と整合させてください。
検証は同じく [`CONTRIBUTING.md`](./CONTRIBUTING.md) の "Development setup and verification" にあるコマンド一式で行います。
`okf/index.md` は機械生成ファイルであり、手編集しません。
