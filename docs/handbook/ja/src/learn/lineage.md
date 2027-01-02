# 8. リネージ

## 目的

データがどこから来て、どこで使われているかを追跡できるようにします。主な用途は次の 2 つです。

- **影響分析:** テーブルを変更したときに影響を受ける範囲の確認（下流への追跡）
- **原因調査:** 数値の誤りがどこで生じたかの特定（上流への追跡）

## 全体の中での位置

dbt が実行のたびに出力するメタデータを、Control Plane が読み取って画面に表示します。dbt が生成するドキュメント（dbt docs）でも確認できます。

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  M[dbt モデル<br/>ref の記述] --> J[manifest.json<br/>依存関係]:::focus
  J --> CP[Control Plane] --> L[Lineage 画面]:::focus
  M --> DG[dbt docs generate] --> DD[dbt docs]:::focus
```

## 基本

| 種類 | 追跡する単位 |
|---|---|
| テーブルリネージ | テーブル間の依存関係 |
| カラムリネージ | カラム間の依存関係 |
| 実行リネージ | どの実行が、いつ、どのデータを読み書きしたか |

リネージを手作業で記録すると、実態とずれていきます。SQL や実行記録から自動的に取得する方法が確実です。

## morrow-glow での使われ方

- dbt が生成するメタデータから、テーブル間の依存関係を取得します。`ref()` で参照を記述しているため、別途の記録は不要です。
- 自作のモデルも自動的に反映されます。

リネージは、次の 2 つの画面で確認できます。

| 画面 | 特徴 |
|---|---|
| [Lineage](../guide/catalog-lineage.md#lineage) | bronze から gold までの全体像を 1 つの図で表示 |
| [dbt docs](../guide/dbt-docs.md) | 別タブで表示。モデルごとに、上流と下流をたどる段数を変えながら、SQL、カラムの説明、テストとあわせて確認 |

カラムリネージには対応していません。dbt でカラムリネージを取得するには SQL の解析機能が必要ですが、使用しているオープンソース版（dbt-oss 2.0.15）には含まれていないためです。

次の図は、標準のテーブルのリネージです。支払いと注文明細の 2 つのファクトを中心に構成しています。

```mermaid
flowchart LR
  subgraph bronze
    b1[raw_stores]
    b2[raw_products]
    b3[raw_customers]
    b4[raw_orders]
    b5[raw_order_items]
    b6[raw_payments]
    b7[raw_returns]
  end
  subgraph silver
    s1[stores]
    s2[products]
    s3[customer_versions]
    s4[orders]
    s5[order_items]
    s6[payments]
    s7[returns]
  end
  subgraph gold
    g1[dim_store]
    g2[dim_product]
    g3[dim_customer_scd2]
    g4[fct_order_items]
    g5[fct_payments]
    g6[dim_date]
  end
  b1 --> s1 --> g1
  b2 --> s2 --> g2
  b3 --> s3 --> g3 --> g4
  b4 --> s4 --> g4
  b5 --> s5 --> g4
  b6 --> s6 --> g5
  b7 --> s7 --> g4
  s1 --> g4
  s6 --> g4
  s4 --> g5
  s1 --> g5
  s1 --> g6
  s4 --> g6
  s6 --> g6
```

図では、`silver.customers` と `silver.product_versions` を省略しています。

## 試してみる

- **場所:** morrow-glow の [Lineage](../guide/catalog-lineage.md)
- **データ:** morrow-glow のデモデータ
- **影響:** なし（参照のみ）

[Lineage](../guide/catalog-lineage.md) で `gold.fct_order_items` を選び、上流のテーブルを bronze までたどってください。次に `silver.orders` を選び、変更した場合に影響を受けるテーブルを確認します。

同じ `fct_order_items` を [dbt docs](../guide/dbt-docs.md#試してみる)でも開くと、依存関係の元になっている `ref()` の記述を、SQL で確認できます。

## 公式ドキュメント

- [View documentation](https://docs.getdbt.com/docs/build/view-documentation)
- [Column-level lineage](https://docs.getdbt.com/docs/explore/column-level-lineage)
- [ref](https://docs.getdbt.com/reference/dbt-jinja-functions/ref)
