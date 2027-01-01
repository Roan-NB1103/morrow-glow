# チュートリアル: 起動からグラフの保存まで

morrow-glow でデータエンジニアリングを学ぶ方のためのチュートリアルです。デモデータの取り込みから、テーブルの作成、指標の定義、グラフの保存までを、1 つの例に沿って進めます。各ツールの利用経験は不要で、基本的な SQL の知識があれば取り組めます。所要時間の目安は、初回のビルドを除いて約 30 分です（推定）。

各画面の詳細は[画面の見方と共通操作](screens.md)を参照してください。画面は英語表示のため、本文中の**太字**は画面上の表記をそのまま示しています。

> **注記:** 手順 5 と 6 は、実際のコンテナイメージを使った API テストで検証済みですが、ブラウザでの通し確認は完了していません。

## 1. 起動

次の環境が必要です。

- Linux
- Docker（Compose および Buildx プラグイン）
- Rust（`rustup` でインストールしたもの）
- メモリ 8 GB、ディスクの空き容量 30 GB（推奨値、推定）

Docker のプラグインがインストールされていることを確認します。

```sh
docker compose version
docker buildx version
```

リポジトリのディレクトリで、次のコマンドを実行します。

```sh
cargo run -q -p morrow-glow-cli -- up       # 初回は約 6 分と、ダウンロードの時間がかかります
cargo run -q -p morrow-glow-cli -- token    # アクセストークンを表示します
```

`up` を実行すると、インストールする内容を質問されます。推奨は **Full install** です。所要時間の詳細は [CLI リファレンス](cli.md#所要時間)を参照してください。オントロジーはバックグラウンドでインストールされるため、完了を待たずに操作を始められます。

`up` の完了時に表示される URL（既定値は <http://127.0.0.1:8000>）をブラウザで開き、アクセストークンでサインインします。アクセストークンがあればすべての操作が可能になるため、第三者と共有しないでください。

## 2. データの取り込み

**Pipelines** を開き、**Retail daily load** の **Run now** をクリックします。ステータスが **Succeeded** になれば完了です。実行中に別の画面へ移動しても、処理は継続します。

データは次の 3 つのレイヤーで管理されます。

| レイヤー | 内容 |
|---|---|
| bronze | 取り込んだままのデータ。各レコードの変更履歴をすべて保持 |
| silver | 重複の排除や型の変換を行った、整形済みのデータ |
| gold | 集計や分析に適した形にまとめたデータ |

## 3. SQL の実行とテーブルの作成

1. **Model editor** を開き、**New query** をクリックして次の SQL を入力します。

   ```sql
   select order_id, store_id, status,
          cast(ordered_at as date) as order_day,
          order_total, currency
   from silver.orders
   ```

2. **Run** をクリックして結果を確認します。この操作は読み取りのみで、テーブルは作成されません。**Chart** タブでは結果をグラフで表示できます。
3. **Save as model** をクリックし、`my_order_days` という名前で保存します。保存先は `gold.my_order_days` になります。
4. **Run this model** をクリックし、ステータスが **Succeeded** になるまで待ちます。これで `gold.my_order_days` テーブルが作成されます。以降は、**Retail daily load** と、このテーブルを含むパイプラインの実行時に更新されます。

`cast(… as date)` で得られるのは UTC 基準の日付です。店舗の現地日付が必要な場合は、標準のモデルでも使用しているマクロ `local_date()` を利用してください。

bronze のテーブルから silver のテーブルを作成する場合は、画面左の一覧で bronze のテーブルを展開し、**New Silver table** をクリックします。

## 4. テーブルの設定

指標を定義する前に、テーブルの集計方法を設定します。**Succeeded** と同じ枠にある **Define a metric** をクリックし、続けて **Say what it means** をクリックします。画面を移動した後は、**Metrics** → **What tables mean** → `gold.my_order_days` から同じ設定画面を開けます。

| 項目 | 意味 | 設定値 |
|---|---|---|
| **On which day does a row count?** | 集計の基準となる日付 | `order_day` |
| **Row key** | 行を一意に識別するカラム | `order_id` を選択 |
| **Group by** | グループ化やフィルターに使うカラム | `status` を選択 |
| **Belongs to** | 関連するテーブル | `store_id` の行で `gold.dim_store` を選択 |

設定後、**Save** をクリックします。**Row key** に指定したカラムの値が重複している場合は、エラーが表示されます。

## 5. 指標の定義

手順 4 の保存が完了すると、指標の定義画面に切り替わります。後から開く場合は、**Metrics** → **Define a metric** をクリックします。次のように入力し、**Save metric** をクリックしてください。

| 項目 | 設定値 |
|---|---|
| **Label** | `Order amount` |
| **Calculation** | `Sum` |
| **Table** | `gold.my_order_days` |
| **Column** | `order_total` |
| **Unit** | `Money, currency in currency` |

**Label** には日本語も使用できます。英数字を含まない場合は、**Name** に英小文字で始まる識別子を入力してください。

保存すると、指標の分析画面が表示されます。**Group by** で `Store` を選択すると、店舗別の金額を確認できます。

### 比率の定義

1 件あたりの注文金額を例に説明します。なお、平均と比率は **In development**（開発中）の機能です。

1. 同じテーブルに、注文件数の指標を定義します。**Label** は `Number of orders`、**Calculation** は `Number of rows` です。
2. もう 1 つ指標を定義します。**Label** を `Amount per order`、**Calculation** を `Ratio of two metrics` とし、**Divide**（分子）に `Order amount`、**By**（分母）に `Number of orders` を指定します。

標準で用意されている指標 `Orders` は、支払い済みかつキャンセルされていない注文のみを集計します。`Order amount` とは集計対象が異なるため、この例の分母には適しません。

## 6. グラフの保存

期間、グループ、グラフの種類を選択し、**Save this chart** をクリックして名前を付けます。保存したグラフは **Metrics** の一覧に表示されます。保存されるのは集計値ではなく表示条件のため、開くたびに最新のデータが反映されます。

## 7. パイプラインの作成（任意）

1. **Pipelines** → **New pipeline** をクリックします。
2. 名前を入力し、更新対象のテーブルを選択して **Save pipeline** をクリックします。
3. **Run now** をクリックして実行します。

**Load new data first** を有効にすると、テーブルを更新する前に bronze への取り込みを行います。

## 停止と再起動

```sh
cargo run -q -p morrow-glow-cli -- down     # 停止（データと保存内容は保持されます）
cargo run -q -p morrow-glow-cli -- up       # 再起動
```

その他のコマンドは [CLI リファレンス](cli.md)、データの保全は[バックアップと復元](backup.md)を参照してください。

## トラブルシューティング

| 症状 | 対処方法 |
|---|---|
| `BuildKit is enabled but the buildx component is missing` と表示される | Buildx プラグインをインストールし、`up` を再実行してください。パッケージ名は、Arch、Manjaro、Ubuntu 標準の Docker では `docker-buildx`、Docker 公式パッケージでは `docker-buildx-plugin` です |
| **Define a metric** が表示されない | 同じ画面で **Run this model** が成功した直後にのみ表示されます。**Metrics** → **What tables mean** から操作してください |
| **Not built yet** または **not built** と表示される | テーブルがまだ作成されていません。自作のテーブルは **Model editor** の **Run this model**、標準のテーブルは **Retail daily load** を実行してください |
| **has the rows of its last run** を含む警告が表示される | 最後の実行より後に、対象または参照元のテーブルの SQL が変更されています。モデルまたはパイプラインを再実行してください |
| 削除できない | 他の指標やテーブルで使用されています。メッセージに表示された使用元を先に変更または削除してください |
| 実行が **Failed** になる | **Open the log** からログを確認してください |
| Control Plane に接続できない旨のメッセージが表示される | `cargo run -q -p morrow-glow-cli -- status` で、停止しているサービスを確認してください |
