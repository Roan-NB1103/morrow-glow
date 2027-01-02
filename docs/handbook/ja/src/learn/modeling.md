# 5. データモデリング

## 目的

分析しやすく、集計を間違えにくいテーブルを設計する工程です。SQL が正しくても、テーブルの設計が不適切だと、誤った数値が得られます。

## 全体の中での位置

silver で業務データを整理し、gold で分析用のテーブルにまとめます。次の図は、売上の分析に使う `gold.fct_order_items` の作られ方です。

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  OI[silver.order_items] --> F[gold.fct_order_items<br/>ファクト]:::focus
  O[silver.orders] --> F
  R[silver.returns] --> F
  P[silver.payments] --> F
  ST[silver.stores] --> F
  CV[silver.customer_versions] --> C[gold.dim_customer_scd2<br/>ディメンション]:::focus
  C --> F
  ST --> DS[gold.dim_store<br/>ディメンション]:::focus
  PR[silver.products] --> DP[gold.dim_product<br/>ディメンション]:::focus
```

## 基本

### 粒度

1 行が何を表すかを**粒度**と呼びます。テーブルを設計するときは、最初に粒度を決めます。

| テーブル | 粒度 |
|---|---|
| `bronze.raw_orders` | 注文の変更 1 件につき 1 行 |
| `silver.orders` | 注文 1 件につき 1 行 |
| `gold.fct_order_items` | 注文明細 1 件につき 1 行 |

粒度を確認せずに集計すると、同じ注文を何度も数えてしまいます。

### ファクトとディメンション

| 種類 | 内容 | 例 |
|---|---|---|
| ファクト | 出来事と数値 | 注文明細、支払い |
| ディメンション | 分析の切り口 | 店舗、商品、顧客、日付 |

ファクトを中心に、ディメンションを周囲に配置する設計を**スタースキーマ**と呼びます。

### 履歴の管理（SCD）

顧客の居住地のように、時間とともに変わる属性の扱い方には、代表的な 2 つの方式があります。

| 方式 | 動作 | 特徴 |
|---|---|---|
| SCD Type 1 | 最新の値で上書き | 単純だが、過去の状態は失われる |
| SCD Type 2 | 変更のたびに行を追加し、有効期間を記録 | 「購入時点の居住地」で集計可能 |

## morrow-glow での使われ方

- `gold.dim_customer_scd2` は SCD Type 2 のテーブルです。`valid_from`（開始。この時刻を含む）から `valid_to`（終了。この時刻を含まない）までが有効期間です。
- 遅れて届いた変更も、発生した時刻に基づいて履歴の正しい位置に反映します。

履歴を管理するテーブルの画面からの作成は、v0.2.0 で対応予定です。

## 試してみる

- **場所:** morrow-glow の [Model editor](../guide/model-editor.md)
- **データ:** morrow-glow のデモデータ（パイプラインの初回実行後に利用可能）
- **影響:** なし（読み取りのみ）

[Model editor](../guide/model-editor.md) で、次の 2 つのクエリの結果を比較してください。

```sql
select count(*) as row_count, count(distinct order_id) as orders
from bronze.raw_orders
```

```sql
select count(*) as row_count, count(distinct order_id) as orders
from silver.orders
```

bronze では行数が注文数を上回り、silver では一致します。

## 実装

[変換とテストの実装](../implement/dbt.md)

## 公式ドキュメント

- [How we structure our dbt projects](https://docs.getdbt.com/best-practices/how-we-structure/1-guide-overview)
- [Marts: Business-defined entities](https://docs.getdbt.com/best-practices/how-we-structure/4-marts)
- [Snapshots](https://docs.getdbt.com/docs/build/snapshots)（dbt 標準の履歴管理機能。morrow-glow では使用していません）
