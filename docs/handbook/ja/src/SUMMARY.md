# 目次

[はじめに](introduction.md)

# 第 1 部 morrow-glow の使い方

- [チュートリアル: 起動からグラフの保存まで](guide/tutorial.md)
- [画面の見方と共通操作](guide/screens.md)
  - [Overview](guide/overview.md)
  - [Catalog と Lineage](guide/catalog-lineage.md)
  - [dbt docs の見方](guide/dbt-docs.md)
  - [Model editor](guide/model-editor.md)
  - [Pipelines](guide/pipelines.md)
  - [Metrics](guide/metrics.md)
  - [Agent audit と Ontology](guide/agent-ontology.md)
- [CLI リファレンス](guide/cli.md)
- [バックアップと復元](guide/backup.md)

# 第 2 部 データエンジニアリングの基本

- [データ基盤の全体像](learn/overview.md)
- [1. 取り込み: dlt](learn/ingestion.md)
- [2. 保存: RustFS、Iceberg、Polaris](learn/storage.md)
- [3. クエリエンジン: DuckDB](learn/duckdb.md)
- [4. 変換: dbt](learn/transformation.md)
- [5. データモデリング](learn/modeling.md)
- [6. データ品質: dbt tests](learn/quality.md)
- [7. オーケストレーション: Dagster](learn/orchestration.md)
- [8. リネージ](learn/lineage.md)
- [9. セマンティックレイヤー: MetricFlow](learn/semantic-layer.md)
- [10. 可視化](learn/visualization.md)
- [11. オントロジーと AI エージェント連携](learn/ontology-agents.md)
- [12. 基盤の構築: Docker Compose](learn/platform.md)
- [13. 基盤の運用: Kubernetes（v2.0.0 で予定）]()

# 第 3 部 実装ガイド

- [実装ガイドの読み方](implement/overview.md)
  - [取り込みの実装](implement/ingestion.md)
  - [変換とテストの実装](implement/dbt.md)
  - [パイプラインの実装](implement/dagster.md)
  - [サービス構成の実装](implement/compose.md)
