# 変換とテストの実装

[クエリエンジン: DuckDB](../learn/duckdb.md)、[変換: dbt](../learn/transformation.md)、[データモデリング](../learn/modeling.md)、[データ品質](../learn/quality.md)、[セマンティックレイヤー](../learn/semantic-layer.md)の各章に対応する実装です。

## ディレクトリ構成

| 場所 | 内容 |
|---|---|
| [`dbt_project.yml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/dbt_project.yml) | プロジェクト全体の設定。更新方式やスキーマの指定 |
| [`catalogs.yml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/catalogs.yml) | 保存先となる Iceberg カタログ（Polaris）への接続 |
| [`models/silver/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/models/silver) | bronze を整形するモデル |
| [`models/gold/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/models/gold) | ファクトとディメンションのモデル |
| [`data-tests/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/data-tests) | SQL で書いた独自のテスト |
| [`macros/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/macros) | 複数のモデルで使う共通の SQL |
| [`editor/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/editor) | Model editor と指標の計算を担うサービス |

## 最初に読むモデル

| 学びたい内容 | ファイル |
|---|---|
| 重複の排除と型の変換 | [`silver/orders.sql`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/silver/orders.sql) |
| スタースキーマのファクト | [`gold/fct_order_items.sql`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/gold/fct_order_items.sql) |
| SCD Type 2 | [`gold/dim_customer_scd2.sql`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/gold/dim_customer_scd2.sql) |
| テストと指標の定義 | [`gold/_gold_models.yml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/gold/_gold_models.yml) |
| 単体テスト | [`gold/_gold_unit_tests.yml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/gold/_gold_unit_tests.yml) |

## 読みどころ

- **テーブルを削除せずに更新:** パイプラインの権限ではテーブルを削除できません。既存のテーブルに変更分を反映する `incremental` を採用しています。
- **店舗の現地日付:** 時刻は UTC で保存し、集計に使う日付は店舗のタイムゾーンに変換します。日付の境界をまたぐ注文を、正しい営業日に計上するためです。
- **型の宣言:** すべてのカラムの型を YAML に宣言し、SQL の結果と異なる場合はエラーにします。
- **ドキュメントの自動生成:** [`dbt_docs.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/scripts/dbt_docs.py) が `dbt docs generate` を実行し、起動時、パイプラインの実行後、モデルの保存後に作り直します。画面の見方は [dbt docs の見方](../guide/dbt-docs.md)を参照してください。

## 詳細な資料

[英語版: demo/dbt/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/README.md)
