![熱帯の海の日の出と morrow glow のロゴ](docs/design-system/banner.jpg)

# MorrowGlow

[English](README.md)

### モダンデータスタックを、自分専用のサンドボックスで学ぶ。

**モダンデータスタックを学ぶエンジニアのための学習プレイグラウンドです。**

初めて触れる技術を会社のクラウドプラットフォームで試すと、共有の dev・stg・prod 環境に影響を与えかねません。費用や権限の制約もあります。morrow-glow なら、手元の PC に用意した自分専用の環境で、気兼ねなく試せます。オープンソースのツール群は連携済みで、演習用の小売データ（合成データ）も付属しています。SQL、パイプライン、指標を自由に編集してみてください。

![Web UI の画面。クエリとグラフ、パイプラインの実行ログ、テーブルのリネージ、店舗別の売上](docs/releases/v0.1.0/tour.gif)

目指しているのは、データ基盤を**使う**だけでなく、**構築**し、**運用**するところまでを、AI アシスタントの助けも借りながら、習熟度に応じて学べる環境です。

> **ステータス: 初期プレビュー（個人のポートフォリオプロジェクト）**
> `v0.1.0` は**学習およびローカル開発専用**です。本番利用、高可用性、セキュリティ認証、サポートには対応していません。実装状況は「[現在の実装状況](#現在の実装状況)」をご覧ください。

本ページは[英語版 README](README.md) の日本語版です。内容に差異がある場合は英語版を正とします。リンク先の設計ドキュメントは英語です。

## 対象者

- dlt、dbt、Dagster、Iceberg、Kubernetes などに**初めて触れ、主に自習で学ぶエンジニア**
- SQL、dbt、BI ツールなどの利用経験があり、**データ基盤の全体像をつかみたい方**
- Microsoft Fabric、AWS、Google Cloud、Snowflake などを業務で使う予定があり、**共有環境に影響を与えずに練習したい方**

## 3 つの学習レベルと 2 つのエディション

| レベル | 学習内容 | エディション | 状況 |
|---|---|---|---|
| 1. 使う | 連携済みの環境での SQL の作成、データモデリング、パイプラインの実行、指標の定義 | Light 版 | **v0.1.0 で一部利用可能** |
| 2. 構築する | 各サービスの個別の構築と連携、設定変更、障害の再現と復旧 | Light 版 | v1.0.0 で予定 |
| 3. 運用する | Kubernetes クラスタの作成と管理、サービスのデプロイ、アップグレード、スケーリング、障害復旧 | Full 版 | v2.0.0 で予定 |

- **Light 版:** メモリ 16 GB の PC 1 台で動作する、Docker Compose ベースの構成
- **Full 版:** 自分の環境に Kubernetes クラスタを構築する構成。必要メモリは Light 版より多いものの、メモリ 16 GB のノート PC での動作を目標とし、Light 版の環境や作成したものを保ったまま拡張できるようにする計画（[ADR-0027](docs/adr/0027-learning-playground.md)）

## 学習できる内容

| ステップ | 内容 | 主な技術 | v0.1.0 対応状況 |
|---|---|---|---|
| 1. 取り込み | 更新・削除・遅延データを含む日次ファイルのレイクハウスへの取り込み | dlt、Apache Iceberg、Apache Polaris、RustFS | 一部実装（デモデータのみ。独自データの追加は v0.2.0 で予定） |
| 2. 変換・モデリング | SQL による Bronze → Silver → Gold の変換、履歴管理 | dbt、DuckDB | 一部実装（画面からの履歴テーブル作成は v0.2.0 で予定） |
| 3. データ品質 | キーの一意性など、実行ごとのデータテスト | dbt tests | 一部実装（画面で設定できるのは Silver テーブルのキーのみ） |
| 4. オーケストレーション | パイプラインの作成、実行、ログ確認、キャンセル | Dagster | 一部実装（手動実行のみ。スケジュール実行は v1.0.0 で予定） |
| 5. リネージ | テーブル間の依存関係の追跡、dbt が生成するドキュメント（dbt docs）の閲覧 | dbt のメタデータ | 実装済み（カラム単位は非対応） |
| 6. セマンティックレイヤー | 指標の一元的な定義と再利用 | MetricFlow | 実装済み（平均と比率は開発中） |
| 7. 可視化 | 期間・グループ・フィルターによる分析、グラフの保存 | Web UI | 一部実装（ダッシュボードは v0.2.0 で予定） |
| 8. オントロジー | 業務概念とテーブルの対応付け | Open Ontologies（RDF、OWL、SHACL） | プレビュー版（サンプルの閲覧のみ。画面での編集は v0.2.0 で対応予定） |
| 9. AI エージェント連携 | 読み取り専用での安全なデータ提供 | MCP | 未実装（v0.2.0 で予定） |
| 10. 基盤の構築・運用 | 各サービスの構築、クラスタの作成と管理 | Docker Compose、Kubernetes | 未実装（サービスの構築演習は v1.0.0、Kubernetes は v2.0.0 で予定） |

このほか v1.0.0 では、自動判定付きの習熟度別演習、Microsoft Fabric・AWS・Google Cloud・Snowflake との機能対応表、ビルド不要のインストール方法の提供を予定しています（[ADR-0023](docs/adr/0023-light-and-full-profiles.md)）。

## v0.1.0（プレビュー）

**SQL の作成からパイプラインの実行、指標の定義、グラフ化までを、ブラウザから操作できます。** v0.1.0 の機能はすべて 2026-12-31 に `main` へマージ済みで、現在は画面の最終確認中です。タグやパッケージは公開していないため、リポジトリをクローンして起動してください。

| SQL エディター | 指標の分析 |
|---|---|
| [![SQL エディターとクエリ結果の折れ線グラフ](docs/releases/v0.1.0/sql-editor-chart.png)](docs/releases.ja.md#v010プレビュー) | [![店舗別の日次売上グラフ](docs/releases/v0.1.0/metric-by-store.png)](docs/releases.ja.md#v010プレビュー) |

- SQL の実行と、dbt モデルとしての保存
- Bronze からの Silver テーブル作成、独自パイプラインの作成・実行・監視・キャンセル
- 売上に関する 5 つの指標の、期間・グループ・フィルターによる分析
- SQL を使わない指標の定義と、グラフの保存

### クイックスタート

必要な環境は、Linux、Docker（Compose および Buildx プラグイン）、Rust です。初回起動にかかる時間は、約 6 分とイメージのダウンロード時間です。オントロジーは、その後バックグラウンドでインストールされます（約 11 分）。

```sh
cargo run -q -p morrow-glow-cli -- up       # 起動後に URL を表示（既定値: http://127.0.0.1:8000）
cargo run -q -p morrow-glow-cli -- token    # サインイン用のアクセストークンを表示
```

- **[チュートリアル](docs/handbook/ja/src/guide/tutorial.md)**: 起動からグラフの保存までの手順
- **[ハンドブック](docs/handbook/ja/src/SUMMARY.md)**: 画面と CLI の説明、データエンジニアリングの基本
- **[リリースノート](docs/releases.ja.md)**: 画面付きの機能紹介と既知の制約

## 特徴

すべてのコンポーネントがオープンソースで、オープンなデータ形式とインターフェースを採用しています。内部の仕組みまで確認でき、コンポーネント単位での置き換えも可能です。

さらに、一般的なモダンデータスタックに**業務の意味を表すレイヤー（オントロジー）**を加えている点が特徴です。「注文明細」のような業務概念を起点に、対応するテーブルとカラム、リネージ、テスト結果、生成元の実行までを 1 つの画面でたどれるようにすることを目指しています。用語集、データカタログ、オーケストレーター、テストレポートに分散しがちな情報を、オントロジー・実行リネージ・指標定義として区別して管理し、相互に関連付けます。

オントロジー画面はプレビュー版です。オントロジーをインストールすると、メニューに表示されます。詳細は[アーキテクチャ概要](docs/architecture/overview.md)をご覧ください。

## 現在の実装状況

| 領域 | 状況 |
|---|---|
| 一括起動（[CLI](apps/cli/README.md)） | 実装済み。イメージのビルド、認証情報とデモデータの生成、全サービスの起動を `up` で実行。公開ポートは `127.0.0.1:8000` のみ。Linux amd64 で E2E テスト合格 |
| レイクハウス（[`deployments/compose/`](deployments/compose/)） | 実装済み。PostgreSQL、RustFS、Apache Polaris で構成。ローカルと CI でスモークテスト合格 |
| デモデータ（[`demo/generator/`](demo/generator/)） | 実装済み。更新・削除・遅延・重複を含む 7 テーブルを、再現可能な形で生成 |
| Bronze への取り込み（[`demo/ingestion/`](demo/ingestion/)） | 実装済み。dlt による増分取り込み。E2E テスト合格 |
| Silver・Gold（[`demo/dbt/`](demo/dbt/)） | 実装済み。dbt-oss 2 と DuckDB による変換。独立して計算した期待値との一致を検証 |
| オーケストレーション（[`demo/dagster/`](demo/dagster/)） | 実装済み。同時実行数は 1。失敗時とリトライ時の動作も検証 |
| Web UI（[`apps/web`](apps/web/)）と API（[`crates/control-plane`](crates/control-plane/)） | 実装済み。Overview、Catalog、Lineage、Model editor、Pipelines、Metrics、Agent audit（サンプルデータ）の各画面を提供。合計の指標の定義とグラフの保存は、ブラウザでも確認済み。平均、比率、削除は API レベルのみ検証済み |
| 画面からのデータセット追加、dev・stg・prod 環境、Registry、読み取り専用 MCP | 未実装（予定） |
| Full 版（Kubernetes） | 未実装（v2.0.0 で予定） |
| クラウドへのデプロイ | 設計のみ（v2.0.0 より後） |

上記は要約です。テスト件数を含む詳細は[英語版](README.md#current-state)に記載しています。

## 技術構成

```mermaid
flowchart LR
    F[日次ファイル]:::source -->|dlt| BR[(Bronze)]:::storage
    BR --> T1[dbt + DuckDB]:::transform --> SI[(Silver)]:::storage
    SI --> T2[dbt + DuckDB]:::transform --> GO[(Gold)]:::storage
    GO --> MF[MetricFlow]:::analytics --> UI[指標・グラフ]:::analytics
    DG[Dagster] -.->|実行順序の管理| T1
    DG -.-> T2
    classDef source stroke:#FF7138,stroke-width:2px
    classDef transform stroke:#F45B9A,stroke-width:2px
    classDef storage stroke:#20D6C5,stroke-width:2px
    classDef analytics stroke:#B4C2D0,stroke-width:2px
```

テーブルは Apache Iceberg 形式で RustFS に保存し、Apache Polaris で管理します。

| 役割 | 採用技術 |
|---|---|
| コントロールプレーン、API | Rust（Axum） |
| カタログ、テーブル形式 | Apache Polaris、Apache Iceberg |
| オブジェクトストレージ | RustFS（S3 互換 API） |
| 取り込み、変換、オーケストレーション | dlt、dbt（dbt-oss 2）、Dagster |
| クエリエンジン | DuckDB |
| オントロジー | Open Ontologies（RDF、OWL、SHACL） |
| セマンティックレイヤー | MetricFlow |
| AI エージェント連携 | 読み取り専用 MCP ゲートウェイ（v0.2.0 で予定） |
| デモデータ | 独自生成の合成小売データ |

配色、フォント、シンボルは[デザインシステム](docs/design-system.ja.md)にまとめています。

コードを読む際は、[ドキュメント一覧](docs/README.md)と[アーキテクチャ概要](docs/architecture/overview.md)を起点にしてください。設計判断の記録は [`docs/adr/`](docs/adr/) にあります。

## 設計方針

- **実践による学習:** データ基盤の一連の流れを 1 台の PC で実行、変更、初期化し、繰り返し試せる構成
- **オープン性と可搬性:** オープンな形式とインターフェースの採用、特定ベンダーのアカウントへの非依存
- **検証済みの情報のみを記載:** テスト済みの内容と、予定・開発中の内容の明確な区別
- **安全な初期設定:** localhost 限定の待ち受け、既定パスワードの排除、各ツールのテレメトリーの無効化

## プロジェクトの運営

個人がベストエフォートで保守しているプロジェクトであり、現在はポートフォリオとして公開しています。サポート、回答時期、リリース時期は保証していません。Issue やフィードバックは歓迎します。詳しくは [`CONTRIBUTING.md`](CONTRIBUTING.md) をご覧ください。

将来、導入支援やトレーニングなどの有償サービスを別途提供する可能性がありますが、本プラットフォームの実行とセルフホストに必要な機能は、すべてオープンソースとして本リポジトリで公開します。

## セキュリティ

脆弱性を発見した場合は、公開の Issue には投稿せず、[`SECURITY.md`](SECURITY.md) の手順に従ってご報告ください。

## ライセンス

ソースコードは [Apache License 2.0](LICENSE) で提供しています（[`NOTICE`](NOTICE)）。デモ用ジェネレーターが生成するデータのライセンスは CC0-1.0 です（[`demo/generator/DATA-LICENSE.md`](demo/generator/DATA-LICENSE.md)）。

## 商標

Apache Polaris、Apache Iceberg、dbt、DuckDB、Dagster、dlt、MetricFlow、RustFS、Open Ontologies、Microsoft Fabric、AWS、Google Cloud、Snowflake、その他の名称は、各権利者の商標または名称です。対応ソフトウェアおよび学習対象の説明のためにのみ使用しています。本プロジェクトは、Microsoft、Amazon Web Services、Google、Snowflake を含む各権利者と提携関係になく、承認や推奨を受けたものではありません。
