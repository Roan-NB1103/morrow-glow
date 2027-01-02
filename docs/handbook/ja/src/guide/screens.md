# 画面の見方と共通操作

起動後に表示される URL をブラウザで開き、アクセストークンでサインインします。手順は[チュートリアル](tutorial.md#1-起動)を参照してください。

## 画面一覧

| 画面 | できること |
|---|---|
| [Overview](overview.md) | 基盤全体の状態と、直近の dbt 実行結果の確認 |
| [Catalog](catalog-lineage.md) | テーブルの一覧と検索 |
| [Lineage](catalog-lineage.md) | テーブル間の依存関係の確認 |
| [Model editor](model-editor.md) | SQL の実行、テーブルの作成 |
| [Pipelines](pipelines.md) | パイプラインの作成、実行、ログの確認 |
| [Metrics](metrics.md) | 指標の分析と定義、グラフの保存 |
| [Ontology](agent-ontology.md) | 業務概念とその関係の確認（プレビュー） |
| [Agent audit](agent-ontology.md) | AI エージェントの操作記録（サンプルデータ） |

## 共通の動作

- **実行は画面から独立:** パイプラインやモデルの実行中に別の画面へ移動しても、処理は継続します。途中で止めるには、**Cancel** を選択します。
- **実行状況の表示:** 実行中の処理は、別の画面へ移動しても画面上部に表示されます。
- **最新情報の取得:** **Refresh** または **Reload** で表示を更新します。
- **対応する表示幅:** PC 向けの表示幅のみに対応しています。
