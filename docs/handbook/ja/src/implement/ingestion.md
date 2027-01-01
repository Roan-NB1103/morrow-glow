# 取り込みの実装

[取り込み: dlt](../learn/ingestion.md) の章に対応する実装です。

## 処理の流れ

```mermaid
flowchart LR
  A[日次ファイル<br/>JSON Lines] --> B[検査<br/>件数・SHA-256]
  M[マニフェスト] --> B
  B --> C[取り込み済みの<br/>ファイルを除外]
  C --> D[dlt で追加]
  D --> E[(bronze のテーブル)]
  D --> F[実行記録]
```

1. **検査:** ファイルの件数とチェックサムを、マニフェストの記載と照合
2. **重複の除外:** bronze に記録されたファイル名とチェックサムから、取り込み済みのファイルを判定
3. **追加:** dlt の `append` で、Iceberg テーブルに行を追加
4. **記録:** 取り込んだ行数、時刻、テーブルの構造をファイルに保存

検査に失敗した場合、そのバッチは取り込まれません。

## 主なファイル

| ファイル | 内容 |
|---|---|
| [`ingest.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/ingest.py) | 取り込み処理の本体 |
| [`bronze.toml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/bronze.toml) | 取り込むテーブルと、届き方（更新時刻付きの行、または変更履歴）の設定 |
| [`.dlt/config.toml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/.dlt/config.toml) | dlt の設定（利用状況の送信は無効） |
| [`generate.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/generator/generate.py) | デモ用の合成データの生成 |

## 読みどころ

- **届いた値を変えない:** 日時や金額も文字列のまま保存します。型の変換は silver で行うため、変換方法を後から見直せます。
- **由来の記録:** 各行に `_mg_source_file`（元のファイル名）、`_mg_source_line`（行番号）、`_mg_batch_date`（バッチの日付）を付けます。
- **書き込みの方式:** dlt は、PyIceberg を使って Polaris 経由で Iceberg テーブルに書き込みます。DuckDB は使用しません。

## 詳細な資料

[英語版: demo/ingestion/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/README.md)
