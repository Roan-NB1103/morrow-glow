# 7. オーケストレーション: Dagster

## 目的

取り込み、変換、テストなどの処理を、正しい順序で確実に実行する工程です。処理が増えると、手作業では順序の管理や失敗時の対応が難しくなります。

## 全体の中での位置

Dagster は、取り込みから変換、テストまでの実行を管理します。

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  U[Pipelines 画面] -->|Run now| CP[Control Plane] --> D[Dagster]:::focus
  D --> A[dlt<br/>bronze の取り込み]
  A --> B[dbt<br/>silver の更新とテスト]
  B --> C[dbt<br/>gold の更新とテスト]
  D --> H[(PostgreSQL<br/>実行履歴)]
```

## 基本

Dagster は、処理の手順ではなく、作り出すデータを中心に定義します。

| 用語 | 意味 |
|---|---|
| アセット（asset） | テーブルやファイルなど、作り出す対象 |
| マテリアライズ（materialize） | アセットを実際に作成、更新すること |
| アセットチェック（asset check） | アセットの品質検査 |
| ジョブ（job） | まとめて実行するアセットの集まり |
| スケジュール（schedule） | 決まった時刻の実行 |
| 実行（run） | ジョブの 1 回分の実行 |

運用では、失敗への備えが重要です。

- **再試行:** 一時的な障害に備え、失敗した処理を自動的に再実行
- **同時実行数の制限:** 同じテーブルへの同時書き込みの防止
- **タイムアウト:** 終わらない処理の打ち切り

## morrow-glow での使われ方

- dlt の取り込みと dbt の各モデルを、それぞれアセットとして扱います。dbt のテストはアセットチェックになります。
- 同時に実行する処理は 1 つです。失敗した場合は、失敗したアセットから最大 2 回まで再試行します。
- 30 分を超えた実行は失敗として扱います。

利用者は Dagster の画面を直接操作せず、[Pipelines](../guide/pipelines.md) から操作します。スケジュール実行は v1.0.0 で対応予定です。

## 試してみる

### morrow-glow の中で試す

- **場所:** morrow-glow の [Pipelines](../guide/pipelines.md)
- **データ:** morrow-glow のデモデータ
- **影響:** bronze、silver、gold のテーブルを更新（再実行しても重複なし）

1. **Retail daily load** の **Run now** をクリックします。
2. 実行中のログを開き、取り込み、silver、gold の順に処理が進むことを確認します。
3. 各テーブルの更新後に、テスト（アセットチェック）が実行されることを確認します。

morrow-glow の Dagster の定義（`demo/dagster/`）を編集する必要はありません。

### Dagster 単体で試す

Dagster の画面とコードの書き方を、小さな例で確認します。

- **場所:** morrow-glow とは別の、練習用のフォルダー。クローンしたリポジトリの中には作成しません
- **データ:** コード内に記述した 2 件の金額
- **影響:** なし（morrow-glow とは無関係の独立した環境）

```sh
mkdir -p ~/dagster-practice && cd ~/dagster-practice
python3 -m venv .venv && . .venv/bin/activate
pip install "dagster==1.13.33" "dagster-webserver==1.13.33"
mkdir -p dagster_home
printf 'telemetry:\n  enabled: false\n' > dagster_home/dagster.yaml   # 利用状況の送信を無効化
export DAGSTER_HOME="$PWD/dagster_home"
```

次の内容を `practice.py` として保存します。

```python
import dagster as dg


@dg.asset
def raw_orders() -> list[int]:
    return [1200, 800]


@dg.asset
def total_amount(raw_orders: list[int]) -> int:
    return sum(raw_orders)


@dg.asset_check(asset=total_amount)
def total_is_positive(total_amount: int) -> dg.AssetCheckResult:
    return dg.AssetCheckResult(passed=total_amount > 0)


if __name__ == "__main__":
    dg.materialize([raw_orders, total_amount, total_is_positive])
```

`total_amount` は引数として `raw_orders` を受け取ります。Dagster はこの引数名から依存関係を判断し、`raw_orders` を先に実行します。

コマンドラインで実行する場合は、次のコマンドを使います。

```sh
python practice.py
```

Dagster の画面で確認する場合は、次のコマンドを実行し、<http://127.0.0.1:3000> を開きます。**Assets** の画面で 2 つのアセットを選択し、**Materialize** をクリックしてください。終了するには `Ctrl+C` を押します。

```sh
dagster dev -f practice.py -h 127.0.0.1 -p 3000
```

## 実装

[パイプラインの実装](../implement/dagster.md)

## 公式ドキュメント

使用バージョン: Dagster 1.13.33

- [Concepts](https://docs.dagster.io/getting-started/concepts)
- [Assets](https://docs.dagster.io/guides/build/assets)
- [Asset checks](https://docs.dagster.io/guides/test/asset-checks)
- [Schedules](https://docs.dagster.io/guides/automate/schedules)
- [Dagster & dbt](https://docs.dagster.io/integrations/dbt)
