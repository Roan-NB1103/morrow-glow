# Catalog と Lineage

## Catalog

データ基盤にあるテーブルの一覧です。**Filter by name** でテーブル名を絞り込めます。

| 列 | 内容 |
|---|---|
| **Name** | テーブル名 |
| **Layer** | bronze、silver、gold のいずれか |
| **Kind** | dbt のモデル、ソースなどの種類 |
| **Materialized** | dbt による実体化の方法 |
| **Upstream** / **Downstream** | 参照元と参照先のテーブル数 |

カラムの一覧は、[Model editor](model-editor.md) の左側にある **Tables** で確認できます。

## Lineage

テーブル間の依存関係を図で表示します。左が参照元（**Upstream**）、右が参照先（**Downstream**）です。自作のテーブルも表示されます。

![bronze、silver、gold のテーブル間の依存関係](../../../images/lineage.png)

次のような場面で使います。

- テーブル変更前の、影響範囲の確認
- 値がおかしいときの、元データまでの追跡

モデルの SQL やカラムの説明とあわせて依存関係を確認したい場合は、左メニューの **dbt docs** を利用できます。使い方は [dbt docs の見方](dbt-docs.md)で説明しています。

リネージの考え方は[第 2 部 8. リネージ](../learn/lineage.md)で説明しています。
