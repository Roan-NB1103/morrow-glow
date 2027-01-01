# Overview

基盤全体の状態を確認する画面です。

| 表示 | 内容 |
|---|---|
| **Tables per layer** | bronze、silver、gold の各レイヤーのテーブル数 |
| **Last dbt run** | 直近の dbt 実行の結果 |
| **Results per resource type** | モデル、テストなどの種類別の結果 |
| **Runs recorded** | 記録されている実行の数 |
| **Problems** | メタデータの読み取り時に見つかった問題。ない場合は **No problems recorded.** と表示 |

起動直後でまだ一度もデータを取り込んでいない場合は、[Pipelines](pipelines.md) で **Retail daily load** を実行してください。

**Control Plane unavailable** と表示された場合は、`morrow-glow status` で停止しているサービスを確認します（[CLI リファレンス](cli.md)）。
