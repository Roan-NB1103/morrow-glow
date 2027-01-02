# 3. クエリエンジン: DuckDB

## 目的

DuckDB は、分析向けの SQL データベースです。専用のサーバーを用意せず、Python や CLI などのプログラムに組み込んで動かします。大量の行を集計する処理を得意とします。

## 基本

### 一般的な使われ方

| 場面 | 使い方 | 例 |
|---|---|---|
| アドホック分析 | 手元のファイルに直接 SQL を実行 | CSV や Parquet の内容確認、ノートブックでの集計 |
| パイプラインの変換処理 | dbt などから呼び出す計算エンジン | 日次のテーブル更新、CI でのモデルの検証 |
| アプリケーションへの組み込み | 画面や API の裏側で集計を実行 | 分析画面、レポートの生成 |

アドホック分析では、テーブルを作らずにファイルを直接参照できます。

```sql
select status, count(*) as orders
from 'orders.csv'
group by status
```

### 他のデータベースとの違い

| | DuckDB | PostgreSQL | Snowflake、BigQuery など |
|---|---|---|---|
| 得意な処理 | 分析（大量の行の集計） | 業務処理（少数の行の読み書き） | 大規模な分析 |
| 動作場所 | プログラムの内部 | サーバー | クラウド |
| 計算能力の上限 | 1 台のマシン | 主に 1 台のマシン | 複数のマシンに分散 |

1 台のマシンに収まる量のデータでは、構成が単純で運用の手間が少ない DuckDB が有力な選択肢になります。多数の利用者が同時に更新する業務システムには向いていません。

### 計算と保存の分離

DuckDB は、独自の形式のファイルにデータを保存できます。一方、Iceberg のテーブルを読み書きする**計算エンジン**としても使えます。この場合、データは Iceberg 側に残るため、別のエンジンからも同じテーブルを参照できます。

## morrow-glow での使われ方

morrow-glow では、DuckDB を計算エンジンとして使います。データは Iceberg テーブルとして RustFS に保存し、DuckDB 自体には保存しません。

```mermaid
flowchart TB
  U[利用者] --> ME[Model editor]
  U --> MT[Metrics]
  U --> PL[Pipelines]
  ME -->|書いた SQL| Q[DuckDB<br/>読み取り専用]
  MT -->|MetricFlow が<br/>生成した SQL| Q
  PL -->|dbt モデル| W[DuckDB<br/>書き込み可能]
  Q -->|読み取り| T[(Iceberg テーブル<br/>bronze・silver・gold)]
  W -->|読み書き| T
  classDef duck fill:#fff1b8,stroke:#b8860b,color:#222
  class Q,W duck
```

| 使われる場所 | 役割 | 利用者ができること |
|---|---|---|
| **Model editor** | 書いた SQL の実行 | **自由に `SELECT` を実行** |
| dbt モデル | silver と gold の作成、更新 | SQL をモデルとして保存し、パイプラインで実行 |
| **Metrics** | 指標の集計 | 画面で指標と条件を選択（SQL の記述は不要） |

dlt による bronze への取り込みには、DuckDB を使いません。

### 利用できる範囲

DuckDB に直接触れられる場所は、**Model editor** です。

| 操作 | 可否 |
|---|---|
| bronze、silver、gold のテーブルに対する `SELECT` | 可能 |
| DuckDB の関数、ウィンドウ関数、`qualify` などの構文 | 可能 |
| 結果のテーブルとしての保存 | 可能（**Save as model** を使用） |
| `INSERT`、`UPDATE`、`DELETE` | 不可 |
| 手元のファイルや外部の URL の参照 | 不可 |
| 拡張機能の追加、設定の変更 | 不可 |
| PC に導入した DuckDB からの接続 | 不可（データ用のポートは非公開） |

## 試してみる

### morrow-glow の中で試す

- **場所:** [Model editor](../guide/model-editor.md) の **New query**
- **データ:** morrow-glow のデモデータ（パイプラインの初回実行後に利用可能）
- **影響:** なし（読み取りのみ）

店舗ごとに、売上の大きい注文明細を 3 件ずつ取り出します。

```sql
select store_id, order_item_id, line_amount
from gold.fct_order_items
qualify row_number() over (
    partition by store_id order by line_amount desc, order_item_id
) <= 3
order by store_id, line_amount desc
```

### DuckDB 単体で試す

- **場所:** morrow-glow とは別の、練習用のフォルダー
- **データ:** コード内で作成する 3 件の注文
- **影響:** なし（morrow-glow とは無関係の独立した環境）

```sh
mkdir -p ~/duckdb-practice && cd ~/duckdb-practice
python3 -m venv .venv && . .venv/bin/activate
pip install "duckdb==2.0.1"
```

次の内容を `practice.py` として保存し、`python practice.py` で実行します。

```python
from pathlib import Path

import duckdb

Path("orders.csv").write_text(
    "order_id,status,amount\n1,paid,1200\n2,paid,800\n3,cancelled,500\n"
)

duckdb.sql("""
    select status, count(*) as orders, sum(amount) as amount
    from 'orders.csv'
    group by status
    order by status
""").show()
```

CSV ファイルを、取り込みの作業なしで集計できることを確認してください。

## 実装

[変換とテストの実装](../implement/dbt.md)

## 公式ドキュメント

使用バージョン: DuckDB 2.0.1

- [Why DuckDB](https://duckdb.org/why_duckdb)
- [SQL introduction](https://duckdb.org/docs/current/sql/introduction)
- [Iceberg extension](https://duckdb.org/docs/2.0/core_extensions/iceberg/catalogs)
