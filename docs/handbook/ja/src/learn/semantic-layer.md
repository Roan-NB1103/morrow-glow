# 9. セマンティックレイヤー: MetricFlow

## 目的

「売上」の定義が部門やレポートごとに異なると、数値が一致せず、議論が進みません。セマンティックレイヤーは、指標の定義を 1 か所にまとめ、どこから参照しても同じ結果が得られるようにする仕組みです。

## 全体の中での位置

MetricFlow は SQL の生成だけを担い、計算は DuckDB が行います。

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  U[Metrics 画面<br/>指標・期間・グループ] --> MF[MetricFlow<br/>SQL の生成]:::focus
  DEF[指標の定義]:::focus --> MF
  MF --> DK[DuckDB] --> R[集計結果]
  G[(gold)] --> DK
```

## 基本

| 用語 | 意味 | 例 |
|---|---|---|
| 指標（metric） | 集計方法を定義した数値 | 売上合計 |
| ディメンション（dimension） | 集計の切り口 | 店舗、商品カテゴリー |
| エンティティ（entity） | テーブルを結合するためのキー | 店舗 ID |
| 時間ディメンション | 集計の基準となる日付 | 支払い完了日 |

MetricFlow は、これらの定義をもとに、必要な結合と集計の SQL を生成します。

### 定義で決めること

売上を例にすると、少なくとも次の点を決める必要があります。

- どの日付で計上するか（注文日、支払い完了日、出荷日）
- キャンセルや返品をどう扱うか
- 対象とする注文の条件は何か

### 平均と比率の注意点

平均や比率は、あとから足し合わせることができません。店舗ごとの平均単価を平均しても、全体の平均単価にはなりません。分子と分母をそれぞれ集計してから割ります。

## morrow-glow での使われ方

- 標準の売上指標は支払い完了日で計上し、キャンセルされた注文を除きます。返品額は、元の売上の日から差し引きます。
- 指標は画面から定義できます。平均と比率は開発中の機能で、v0.2.0 で仕様を見直す予定です。

## 試してみる

- **場所:** morrow-glow の [Metrics](../guide/metrics.md)
- **データ:** morrow-glow のデモデータ
- **影響:** なし（参照のみ）

[Metrics](../guide/metrics.md) で **Average order value** を店舗別に表示し、各店舗の値の単純平均と全体の値を比べてください。店舗ごとの注文数が異なるため、両者は通常一致しません。

## 実装

[変換とテストの実装](../implement/dbt.md)

## 公式ドキュメント

使用バージョン: MetricFlow 0.214.0

- [About MetricFlow](https://docs.getdbt.com/docs/build/about-metricflow)
- [Semantic models](https://docs.getdbt.com/docs/build/semantic-models)
- [Metrics overview](https://docs.getdbt.com/docs/build/metrics-overview)
