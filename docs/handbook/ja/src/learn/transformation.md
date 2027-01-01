# 3. 変換: dbt と DuckDB

## 目的

取り込んだデータを、分析に使える形へ整える工程です。

- **DuckDB** は、SQL を実行するクエリエンジンです。サーバーを用意せずに、分析向けの集計を高速に処理できます。
- **dbt** は、SQL で書いた変換処理を管理するツールです。実行順序の決定、テーブルの作成、テスト、文書化を担います。

## 基本

### モデルと `ref()`

dbt では、1 つの `SELECT` 文を 1 つのファイルに書きます。これを**モデル**と呼びます。`CREATE TABLE` を書く必要はありません。

```sql
select
    store_id,
    count(*) as orders
from {{ ref('orders') }}
group by store_id
```

他のモデルは `{{ ref('モデル名') }}` で参照します。dbt はこの記述から依存関係を把握し、正しい順序で実行します。

### マテリアライゼーション

モデルの結果をどのように保存するかを指定します。

| 種類 | 動作 |
|---|---|
| `view` | クエリだけを保存し、参照時に計算 |
| `table` | 実行のたびにテーブル全体を作り直す |
| `incremental` | 新しいデータや変更されたデータだけを反映 |
| `ephemeral` | 保存せず、参照元の SQL に埋め込む |

### ウィンドウ関数による最新行の抽出

変更履歴から最新の状態を取り出す処理は、データエンジニアリングで頻繁に使います。

```sql
select order_id, status, updated_at
from (values
    (1, 'placed',  date '2026-12-01'),
    (1, 'shipped', date '2026-12-03'),
    (2, 'placed',  date '2026-12-02')
) as t(order_id, status, updated_at)
qualify row_number() over (partition by order_id order by updated_at desc) = 1
```

結果は、注文 1 が `shipped`、注文 2 が `placed` の 2 行です。

## morrow-glow での使われ方

- 標準の silver と gold のモデルは `incremental` で更新します。多くは `merge` 方式ですが、`gold.dim_customer_scd2` は顧客単位で履歴を置き換えます。
- 自作のモデルは、実行のたびに全行を入れ替えます。
- **Model editor** で保存した SQL は、dbt モデルに変換されます。`silver.orders` のようなテーブル名は、自動的に dbt の参照に置き換わります。

実装: [`demo/dbt/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt)

## 試してみる

上の最新行の抽出は、[Model editor](../guide/model-editor.md) の **New query** にそのまま貼り付けて実行できます。`qualify` の行を削除して再実行し、結果の違いを確認してください。

## 公式ドキュメント

使用バージョン: dbt-oss 2.0.15、DuckDB 2.0.1

- [SQL models](https://docs.getdbt.com/docs/build/sql-models)
- [ref](https://docs.getdbt.com/reference/dbt-jinja-functions/ref)
- [Incremental models](https://docs.getdbt.com/docs/build/incremental-models)
- [DuckDB: SQL introduction](https://duckdb.org/docs/current/sql/introduction)
- [DuckDB: Iceberg extension](https://duckdb.org/docs/2.0/core_extensions/iceberg/catalogs)
