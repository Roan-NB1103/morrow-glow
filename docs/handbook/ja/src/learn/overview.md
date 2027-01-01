# データ基盤の全体像

## 目的

業務システムのデータは、そのままでは分析に向きません。システムごとに形式が異なり、変更や削除も発生します。データ基盤は、こうしたデータを集め、整え、誰もが同じ意味で使える形にして提供する仕組みです。

モダンデータスタックとは、この仕組みを、役割の異なる複数のツールの組み合わせで構築する考え方です。

## 工程と技術

| 工程 | 役割 | morrow-glow で使う技術 |
|---|---|---|
| [取り込み](ingestion.md) | 外部のデータを基盤に集める | dlt |
| [保存](storage.md) | ファイルをテーブルとして管理する | RustFS、Apache Iceberg、Apache Polaris |
| [変換](transformation.md)・[モデリング](modeling.md) | 分析しやすい形に整える | dbt、DuckDB |
| [データ品質](quality.md) | データの誤りを検出する | dbt tests |
| [オーケストレーション](orchestration.md) | 処理を正しい順序で実行する | Dagster |
| [リネージ](lineage.md) | データの由来と影響範囲を追跡する | dbt のメタデータ |
| [セマンティックレイヤー](semantic-layer.md) | 指標の定義を一元化する | MetricFlow |
| [可視化](visualization.md) | 結果をグラフで伝える | Web UI |

## ETL と ELT

変換してから保存する方式を ETL、先に保存してから変換する方式を ELT と呼びます。morrow-glow は ELT を採用しています。取り込んだままのデータを残しておくことで、変換のロジックを変更しても、元データからやり直せます。

## メダリオンアーキテクチャ

データを品質の段階に応じて 3 つのレイヤーに分ける設計です。

| レイヤー | 内容 | 主な利用者 |
|---|---|---|
| bronze | 取り込んだままのデータ | データエンジニア |
| silver | 重複の排除や型の変換を行った、整形済みのデータ | データエンジニア、アナリスト |
| gold | 集計や分析に適した形にまとめたデータ | アナリスト、業務担当者 |

レイヤーを分けると、問題が起きた段階を特定しやすくなります。また、同じ整形処理を何度も書かずに済みます。

## 公式ドキュメント

- [Medallion architecture（Azure Databricks）](https://learn.microsoft.com/azure/databricks/lakehouse/medallion)
- [Introduction（dbt）](https://docs.getdbt.com/docs/introduction)
