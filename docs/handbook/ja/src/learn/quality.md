# 6. データ品質: dbt tests

## 目的

データの誤りを、利用者が気付く前に検出する工程です。処理が正常に終了しても、データが正しいとは限りません。

## 全体の中での位置

テストは、テーブルを作成した直後に実行します。

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  B[(bronze)] --> T1[テスト]:::focus --> S[(silver)] --> T2[テスト]:::focus --> G[(gold)] --> T3[テスト]:::focus
  T3 --> U[指標・グラフ]
```

## 基本

### データテスト

dbt のデータテストは、条件に違反する行を探すクエリです。該当する行が 1 件もなければ合格です。標準では次の 4 種類を利用できます。

| テスト | 検査内容 |
|---|---|
| `unique` | 値が重複していない |
| `not_null` | 値が欠けていない |
| `accepted_values` | 値が、指定した一覧のいずれかに一致する |
| `relationships` | 参照先のテーブルに対応する行が存在する |

テストは、モデルの設定ファイル（YAML）に記述します。

```yaml
models:
  - name: dim_store
    columns:
      - name: store_id
        data_tests:
          - unique
          - not_null
```

### 単体テスト

データテストが実際のデータを検査するのに対し、単体テスト（unit test）は、用意した入力に対して SQL が期待どおりの結果を返すかを検査します。

### 最初に設定するテスト

すべてのテーブルで、まず主キーに `unique` と `not_null` を設定します。この 2 つで、粒度の誤りによる重複を検出できます。

## morrow-glow での使われ方

- パイプラインの実行時に、各テーブルのテストを自動的に実行します。
- SCD Type 2 の有効期間が重複していないことなど、独自のテストも用意しています。
- 自作の silver のテーブルには、保存時に指定したキーのテストを設定します。
- **Run this model** による単体の実行では、テストは実行されません。

## 試してみる

- **場所:** morrow-glow の [Model editor](../guide/model-editor.md)
- **データ:** morrow-glow のデモデータ（パイプラインの初回実行後に利用可能）
- **影響:** なし（読み取りのみ）

[Model editor](../guide/model-editor.md) で、`unique` に相当する検査を実行できます。結果が 0 行であれば合格です。

```sql
select store_id, count(*) as row_count
from gold.dim_store
group by store_id
having count(*) > 1
```

## 実装

[変換とテストの実装](../implement/dbt.md)

## 公式ドキュメント

- [Data tests](https://docs.getdbt.com/docs/build/data-tests)
- [Unit tests](https://docs.getdbt.com/docs/build/unit-tests)
