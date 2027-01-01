# サービス構成の実装

[保存: RustFS、Iceberg、Polaris](../learn/storage.md)と[基盤の構築: Docker Compose](../learn/platform.md)の章に対応する実装です。

## Compose ファイル

| ファイル | 起動するサービス |
|---|---|
| [`compose.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/compose.yaml) | PostgreSQL、RustFS、Polaris |
| [`compose.control-plane.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/compose.control-plane.yaml) | Control Plane、Web UI |
| [`compose.dagster.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/compose.dagster.yaml) | Dagster の各サービス、Model editor |
| [`compose.ingest.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/compose.ingest.yaml) | 開発者用の取り込みコマンド |

## イメージ

`morrow-glow` で始まる 3 つのイメージは、手元でビルドします。

| イメージ | 内容 | 定義 |
|---|---|---|
| `morrow-glow` | Control Plane、Web UI | [`control-plane/Dockerfile`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/control-plane/Dockerfile) |
| `morrow-glow-dagster` | Dagster の API と daemon | [`pipeline/Dockerfile`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/pipeline/Dockerfile) |
| `morrow-glow-pipeline` | dlt、dbt、DuckDB、MetricFlow | 同上 |

オントロジーのエンジンはイメージに含めず、バックグラウンドで個別にビルドします（[`ontology/Dockerfile`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/ontology/Dockerfile)）。

## 起動時の初期設定

サービスの起動前に、一度だけ動くコンテナが準備を行います。

- [`polaris/db-setup.sh`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/polaris/db-setup.sh): Polaris 用データベースの作成
- [`dagster/db-setup.sh`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/dagster/db-setup.sh): Dagster 用データベースの作成
- [`lakehouse/bootstrap.sh`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/lakehouse/bootstrap.sh): バケット、カタログ、読み取り用と書き込み用の権限の作成

## 読みどころ

- **ネットワークの分離:** データを扱うサービスは、外部に通信できない内部ネットワークに配置しています。
- **権限の分離:** パイプラインは書き込み用、Model editor と指標は読み取り専用の認証情報を使用します。
- **認証情報の受け渡し:** 生成した認証情報を、環境変数ではなくファイルとしてコンテナに渡します。

## 詳細な資料

[英語版: deployments/compose/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/README.md)
