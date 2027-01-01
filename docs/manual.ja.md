# マニュアル: デモの起動から自分のグラフまで

[English](manual.md)

morrow-glow を使って、ブラウザでデータエンジニアリングを学ぶ人のための手順書です。各ツールの経験は要りません。SQL を少し読めれば進められます。何もない状態から始めて、グラフを保存するまでを 1 つの例で進めます。初回のビルドが終わってから 30 分ほど（推定）の内容です。できることの一覧は[リリース](releases.ja.md)にあります。**太字**は画面に表示される名前です（画面は英語です）。

> 5 と 6 の操作は、本物のイメージを使った API の試験に合格していますが、ブラウザで最後まで試した人はまだいません。

## 1. 起動する

Linux、Docker（Compose と Buildx のプラグイン）、`rustup` で入れた Rust が必要です。メモリ 8 GB、空きディスク 30 GB を推奨します（推定）。まず Docker を確認します。

```sh
docker compose version
docker buildx version
```

次に、クローンしたフォルダの中で実行します。

```sh
cargo run -q -p morrow-glow-cli -- up       # 初回は 20 分以上かかります
cargo run -q -p morrow-glow-cli -- token    # アクセストークンを表示します
```

`up` が表示したアドレス（通常は <http://127.0.0.1:8000>）を開き、トークンでサインインします。このトークンですべての操作ができるので、人に渡さないでください。

## 2. データを読み込む

**Pipelines** を開き、**Retail daily load** の **Run now** を押して、**Succeeded** になるまで待ちます。その間に別の画面へ移っても、実行は続きます。

データには 3 つの層があります。**bronze** は読み込んだままのデータで、各行の過去の版もすべて残っています。**silver** は整えたデータで、1 件につき 1 行です。**gold** は分析に使う形のデータです。

## 3. SQL を書いてテーブルとして保存する

1. **Model editor** を開き、**New query** を押して、次を貼り付けます。

   ```sql
   select order_id, store_id, status,
          cast(ordered_at as date) as order_day,
          order_total, currency
   from silver.orders
   ```

2. **Run** を押すと結果が表示されます。読み取るだけで、テーブルは作られません。**Chart** でグラフにもできます。
3. **Save as model** を押し、`my_order_days` という名前で保存します。`gold.my_order_days` になります。
4. **Run this model** を押し、**Succeeded** になるまで同じ画面で待ちます。これでテーブルができ、以後はパイプラインの実行のたびに作り直されます。

`cast(… as date)` は UTC での日付になります。店舗の時間帯での日付にするには、プロジェクトのモデルと同じく、マクロ `local_date()` を使います。

Bronze から始める場合は、左の一覧で bronze のテーブルを開き、**New Silver table** を押します。

## 4. テーブルの意味を決める

**Succeeded** の横の **Define a metric** を押し、**Say what it means** に進みます。画面を離れた後は、**Metrics** → **What tables mean** → `gold.my_order_days` から進めます。

| 場所 | 選ぶもの |
|---|---|
| **On which day does a row count?**（行をどの日に数えるか） | `order_day` |
| `order_id` の行 | **Row key**（行のキー）にチェック |
| `status` の行 | **Group by**（グループ分け）にチェック |
| `store_id` の行 | **Belongs to**（つながる先）で `gold.dim_store` |

**Save** を押します。1 行を特定できないキーは断られます。

## 5. 指標を定義する

**Save** を押すとフォームが開きます。後から開くときは、**Metrics** → **Define a metric** です。

| 欄 | 入れるもの |
|---|---|
| **Label** | `Order amount`（日本語でも構いません。その場合は **Name** に英字の名前を入れます） |
| **Calculation** | `Sum` |
| **Table** | `gold.my_order_days` |
| **Column** | `order_total` |
| **Unit** | `Money, currency in currency` |

**Save metric** を押すと指標の画面が開きます。**Group by** を `Store` にすると、店舗別に表示されます。

割り算を作るときは、まず同じテーブルにもう 1 つ指標を定義します。**Label** は `Number of orders`、計算は `Number of rows`（行数）です。次に、**Label** を `Amount per order`、計算を `Ratio of two metrics`、**Divide**（割られる数）を `Order amount`、**By**（割る数）を `Number of orders` にした指標を作ります。これで、どちらも同じ注文を数えます。用意済みの指標 `Orders` は、支払い済みで取り消されていない注文だけを数えるので、ここでは使いません。平均と割り算には **In development**（開発中）と表示されます。

## 6. グラフを保存する

期間、グループ分け、グラフの種類を選び、**Save this chart** を押して名前を付けます。保存したグラフは **Metrics** に並びます。保存されるのは数値ではなく選んだ条件なので、開くたびに最新の数値が表示されます。

## 7. 自分のパイプラインを作る（任意）

**Pipelines** → **New pipeline** で名前を付け、最新にするテーブルを選んで **Save pipeline** を押し、**Run now** で実行します。**Load new data first** を選ぶと、先に Bronze へデータを読み込みます。

## 止める・再開する

```sh
cargo run -q -p morrow-glow-cli -- down     # 停止します。データと保存したものは残ります
cargo run -q -p morrow-glow-cli -- up       # 続きから再開します
```

バックアップと復元の手順は、[Compose の README](../deployments/compose/README.md#backup-and-restore)（英語）にあります。

## うまくいかないとき

| 表示 | すること |
|---|---|
| `BuildKit is enabled but the buildx component is missing` | Buildx を入れます。Arch、Manjaro と、Ubuntu 標準の Docker では `docker-buildx`、Docker 公式のパッケージでは `docker-buildx-plugin` です。その後、もう一度 `up` を実行します |
| **Define a metric** がない | 同じ画面で **Run this model** が成功した後だけ表示されます。**Metrics** → **What tables mean** から進んでください |
| **Not built yet** または **not built** | テーブルがまだありません。自分のテーブルなら **Model editor** で開いて **Run this model** を押し、用意済みのテーブルなら **Retail daily load** を実行します |
| … **has the rows of its last run** | そのテーブルか元のテーブルの SQL が、最後の実行より後に変わっています。モデルかパイプラインをもう一度実行します |
| 削除を断られる | まだ使われています。メッセージに出る使用元を先に削除します |
| 実行が **Failed** になる | **Open the log** で理由を確認します |
| Control Plane が使えないと表示される | `cargo run -q -p morrow-glow-cli -- status` で、動いていない部分を確認します |
