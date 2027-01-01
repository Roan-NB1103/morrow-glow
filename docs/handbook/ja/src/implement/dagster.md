# パイプラインの実装

[オーケストレーション: Dagster](../learn/orchestration.md) の章に対応する実装です。

## サービスの関係

```mermaid
flowchart LR
  CP[Control Plane] -->|実行の依頼| W[dagster-webserver-ops]
  W --> DB[(PostgreSQL<br/>実行履歴)]
  DM[dagster-daemon] -->|順番待ちの実行を開始| C[dagster-code<br/>dlt・dbt を実行]
  DB --- DM
  W --> C
```

| サービス | 役割 |
|---|---|
| `dagster-webserver-ops` | 実行の依頼と状態の確認を受け付ける API |
| `dagster-daemon` | 順番待ち、再試行、時間切れの管理 |
| `dagster-code` | アセットの定義の提供と、dlt・dbt の実行 |

## 主なファイル

| ファイル | 内容 |
|---|---|
| [`definitions.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/src/mg_dagster/definitions.py) | ジョブ `retail_daily` とスケジュールの定義 |
| [`bronze.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/src/mg_dagster/bronze.py) | dlt の取り込みをアセットとして定義 |
| [`defs/dbt/defs.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/src/mg_dagster/defs/dbt/defs.yaml) | dbt プロジェクトをアセットとして読み込む設定 |
| [`instance/dagster.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/instance/dagster.yaml) | 同時実行数、再試行、制限時間 |
| [`compose.dagster.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/compose.dagster.yaml) | 各サービスの起動設定 |

## 読みどころ

- **dbt モデルの自動取り込み:** dbt のモデルとテストは、dagster-dbt がアセットとアセットチェックに変換します。モデルを追加しても、Dagster 側のコードを書く必要はありません。
- **失敗した箇所からの再試行:** `dagster/retry_strategy: FROM_ASSET_FAILURE` により、成功済みのアセットは再実行しません。
- **停止中のスケジュール:** 毎日 6 時（UTC）のスケジュールを定義していますが、v1.0.0 までは停止状態です。

## 詳細な資料

[英語版: demo/dagster/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/README.md)
