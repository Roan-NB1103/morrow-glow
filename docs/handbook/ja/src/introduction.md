# はじめに

morrow-glow は、モダンデータスタックを学ぶエンジニアのための学習プレイグラウンドです。会社の共有環境に影響を与えることなく、手元の PC でデータ基盤を試せます。

本書は 3 部構成です。

- **第 1 部 morrow-glow の使い方:** 各画面の機能と操作、CLI の説明
- **第 2 部 データエンジニアリングの基本:** 取り込みから可視化までの各工程と、そこで使う技術の基礎
- **第 3 部 実装ガイド:** morrow-glow のソースコードの構成と読みどころ

## 全体のアーキテクチャ

利用者はブラウザから Web UI を操作し、各サービスは Control Plane を経由して動作します。図の下段では、データが左から右へ、取り込み、変換、集計の順に流れます。

```mermaid
flowchart TB
  U((利用者)) --> WEB[Web UI]
  WEB --> CP[Control Plane]
  CP -->|実行の依頼| DG[Dagster]
  CP -->|SQL・指標| ME[Model editor<br/>DuckDB・MetricFlow]
  CP --> ON[Open Ontologies]
  subgraph PIPE[データの流れ]
    direction LR
    F[日次ファイル] -->|dlt| BR[(bronze)]
    BR -->|dbt + DuckDB| SI[(silver)]
    SI -->|dbt + DuckDB| GO[(gold)]
  end
  DG -->|順序を管理して実行| PIPE
  ME -->|読み取り| PIPE
```

bronze、silver、gold は Iceberg 形式のテーブルです。ファイルは RustFS に、テーブルの所在は Polaris に保存します。

| 構成要素 | 役割 | 解説 |
|---|---|---|
| Web UI、Control Plane | 画面の提供と、各サービスの呼び出し | [画面の見方](guide/screens.md) |
| dlt | ファイルの取り込み | [1 章](learn/ingestion.md) |
| RustFS、Iceberg、Polaris | テーブルの保存と管理 | [2 章](learn/storage.md) |
| DuckDB | SQL の実行 | [3 章](learn/duckdb.md) |
| dbt | 変換処理とテストの管理 | [4 章](learn/transformation.md)、[6 章](learn/quality.md) |
| Dagster | 実行順序と失敗時の管理 | [7 章](learn/orchestration.md) |
| MetricFlow | 指標の SQL の生成 | [9 章](learn/semantic-layer.md) |
| Open Ontologies | 業務概念の管理（プレビュー） | [11 章](learn/ontology-agents.md) |
| Docker Compose | 全サービスの起動 | [12 章](learn/platform.md) |

## 読み進め方

| 目的 | 読む順序 |
|---|---|
| まず動かしたい | [チュートリアル](guide/tutorial.md) |
| 画面の機能を調べたい | [画面の見方と共通操作](guide/screens.md)から該当する画面へ |
| 基礎から学びたい | [データ基盤の全体像](learn/overview.md)から順に |
| ソースコードを読みたい | [実装ガイドの読み方](implement/overview.md) |

第 2 部の各章は、「目的」「全体の中での位置」「基本」「morrow-glow での使われ方」「試してみる」「実装」「公式ドキュメント」の順で構成しています。

「試してみる」には、作業する場所と使うデータ、morrow-glow への影響を記載しています。

| 場所 | 説明 |
|---|---|
| **morrow-glow の中** | 起動中の画面と、morrow-glow のデモデータを使用 |
| **練習用のフォルダー** | morrow-glow とは別のフォルダーと Python の仮想環境を使用。クローンしたリポジトリは変更しない |

## 対象バージョン

本書は v0.1.0（プレビュー）を対象としています。未実装の機能は、予定しているバージョンを添えて記載しています。画面は英語表示のため、本文中の**太字**は画面上の表記をそのまま示しています。

各ツールの仕様は更新されます。本書では基本的な考え方を説明し、最新の仕様は各章末の公式ドキュメントに委ねます。リンク先は 2027-01-01 に確認しました。

> v0.1.0 は学習およびローカル開発専用です。実在する個人のデータや業務データは使用しないでください。
