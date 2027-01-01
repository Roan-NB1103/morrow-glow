# 1. 取り込み: dlt

## 目的

ファイル、API、データベースなどにあるデータを、データ基盤へ集める工程です。一度だけの取り込みは簡単ですが、毎日、重複も欠落もなく続けるには工夫が必要です。

dlt は、取り込み処理を Python で記述するライブラリです。データの構造の推定、テーブルの作成、読み込み状態の管理を担います。

## 基本

| 用語 | 意味 |
|---|---|
| リソース（resource） | 取り込むデータの単位。多くの場合、1 つのテーブルに対応 |
| ソース（source） | リソースをまとめたもの |
| デスティネーション（destination） | 書き込み先 |
| パイプライン（pipeline） | ソースからデスティネーションへデータを運ぶ処理 |

書き込み方法は `write_disposition` で指定します。

| 値 | 動作 | 向いているデータ |
|---|---|---|
| `append` | 既存のデータに追加 | ログ、変更履歴 |
| `replace` | 全件を置き換え | 小さなマスターデータ |
| `merge` | キーが一致する行を更新し、ない行を追加 | 更新が発生するデータ |

前回からの差分だけを取り込む方法を**増分取り込み**と呼びます。データ量が多い場合に、処理時間と負荷を抑えられます。

## morrow-glow での使われ方

- 日次のファイルを `append` で bronze に追加し、変更履歴をすべて残します。
- 取り込み前に、ファイルの内容と件数がマニフェスト（ファイルの一覧表）と一致することを検査します。
- 取り込み済みのファイルは対象から除くため、再実行しても重複しません。

実装: [`demo/ingestion/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/ingestion)

## 試してみる

dlt 単体の動作は、次のコードで確認できます。Python の仮想環境で実行してください。

```sh
pip install "dlt[duckdb]==1.33.0"
export RUNTIME__DLTHUB_TELEMETRY=false   # 利用状況の送信を無効化
```

```python
import dlt

orders = [
    {"order_id": 1, "status": "placed", "amount": 1200},
    {"order_id": 2, "status": "paid", "amount": 800},
]

pipeline = dlt.pipeline(
    pipeline_name="practice",
    destination="duckdb",
    dataset_name="bronze",
)
info = pipeline.run(orders, table_name="orders", write_disposition="append")
print(info)
```

2 回実行すると、`bronze.orders` は 4 行になります。`append` は重複を確認しないためです。同じデータを 2 回取り込んでも結果が変わらない性質を**冪等性**と呼び、取り込み処理の設計で特に重要です。

## 公式ドキュメント

使用バージョン: dlt 1.33.0

- [Introduction](https://dlthub.com/docs/intro)
- [How dlt works](https://dlthub.com/docs/reference/explainers/how-dlt-works)
- [Resource](https://dlthub.com/docs/general-usage/resource)
- [Incremental loading](https://dlthub.com/docs/general-usage/incremental-loading)
- [Schema contracts](https://dlthub.com/docs/general-usage/schema-contracts)
