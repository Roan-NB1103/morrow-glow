# 6. オーケストレーション: Dagster

## 目的

取り込み、変換、テストなどの処理を、正しい順序で確実に実行する工程です。処理が増えると、手作業では順序の管理や失敗時の対応が難しくなります。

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

実装: [`demo/dagster/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dagster)

## 試してみる

Dagster 単体の動作は、次のコードで確認できます。Python の仮想環境で実行してください。

```sh
pip install "dagster==1.13.33"
mkdir -p dagster_home
printf 'telemetry:\n  enabled: false\n' > dagster_home/dagster.yaml   # 利用状況の送信を無効化
export DAGSTER_HOME="$PWD/dagster_home"
```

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

## 公式ドキュメント

使用バージョン: Dagster 1.13.33

- [Concepts](https://docs.dagster.io/getting-started/concepts)
- [Assets](https://docs.dagster.io/guides/build/assets)
- [Asset checks](https://docs.dagster.io/guides/test/asset-checks)
- [Schedules](https://docs.dagster.io/guides/automate/schedules)
- [Dagster & dbt](https://docs.dagster.io/integrations/dbt)
