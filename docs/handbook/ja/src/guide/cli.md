# CLI リファレンス

起動、停止、状態確認などの管理操作は、コマンドラインで行います。リポジトリ内のディレクトリで実行してください。

```sh
cargo run -q -p morrow-glow-cli -- <コマンド>
```

以下では `morrow-glow <コマンド>` と表記します。

| コマンド | 内容 |
|---|---|
| `up` | 認証情報とデモデータの生成、イメージのビルド、全サービスの起動 |
| `token` | サインイン用のアクセストークンの表示 |
| `status` | 各サービスの状態の表示。停止または異常なサービスがある場合、終了コードは 1 |
| `down` | 全サービスの停止。データと認証情報は保持 |
| `doctor` | 稼働中の環境の設定診断 |
| `extract dbt` / `extract dlt` | dbt や dlt の実行結果からのメタデータの抽出（開発者向け） |

## `up`

初回は、インストールする内容を質問します。

```text
Edition
  1  Light  Docker Compose on this computer
  2  Full   Light and Kubernetes (planned for v2.0.0)
Choose [1]:

Light
  1  Full install (suggested): every feature
  2  Select features
Choose [1]:
```

**Select features** では、次の機能の要否を個別に選択できます。

| 機能 | 内容 | インストールしない場合 |
|---|---|---|
| Metrics | 指標の定義とグラフ | メニューの **Metrics** が無効 |
| Ontology（プレビュー） | テーブルの業務上の意味の確認 | メニューの **Ontology** が無効 |

選択後に必要なディスク容量と所要時間の目安が表示されます。`y` を入力すると、インストールを開始します。

### 所要時間

@@TIMES@@

進み具合は、画面下部の 1 行のプログレスバーで確認できます。詳細なログは `data/local/up.log` に保存されます。

### オプション

| オプション | 内容 |
|---|---|
| `--select` | 質問を再度表示し、機能を追加または変更 |
| `--with <機能>` | 質問なしで機能を指定。`all`、`none`、または `metrics,ontology` のようなカンマ区切りの一覧 |
| `--yes` | 開始前の確認を省略 |
| `--rebuild` | ビルド済みのイメージを使わず、最初から作り直す |

何度実行しても問題ありません。作成済みの認証情報とデータはそのまま利用されます。

### 環境変数

| 環境変数 | 内容 |
|---|---|
| `MG_WEB_PORT` | Web UI のポート番号（既定値: 8000） |
| `COMPOSE_PROJECT_NAME` | Docker Compose のプロジェクト名（既定値: `morrow-glow`） |

ポート 8000 を別のアプリケーションが使用している場合の例:

```sh
MG_WEB_PORT=8080 cargo run -q -p morrow-glow-cli -- up
```

## `doctor`

公開ポート、ヘルスチェック、認証情報の扱いなどを検査し、項目ごとに `ok`、`warn`、`FAIL`、`skip` のいずれかを表示します。

| 終了コード | 意味 |
|---|---|
| 0 | 問題なし |
| 1 | 1 つ以上の項目で失敗 |
| 2 | コマンドの指定に誤り |

メモリやディスクの空き容量など、起動前の検査には対応していません。

## データの削除

`down` ではデータは削除されません。すべてのデータを削除して最初からやり直す機能は、CLI では未提供です。開発者向けのスクリプト `deployments/compose/scripts/reset.sh` を利用できます。オプションなしでは削除対象の表示のみで、`--yes` を付けると削除されます。削除したデータは、バックアップがない限り元に戻せません。

開発者向けの詳細: [英語版: apps/cli/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/apps/cli/README.md)
