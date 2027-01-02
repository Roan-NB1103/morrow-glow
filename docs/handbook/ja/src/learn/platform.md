# 12. 基盤の構築: Docker Compose

> 各サービスを個別に構築する演習は、v1.0.0 で提供予定です。この章では、現在の構成と基本的な考え方を説明します。

## 目的

ここまでに紹介したツールを、連携した 1 つの環境として動かす工程です。Docker Compose を使うと、複数のコンテナの構成を 1 つの設定ファイルで管理できます。

## 全体の中での位置

Docker Compose は、これまでの章で紹介したすべてのサービスを起動します。矢印は通信の方向です。

```mermaid
flowchart TB
  B((ブラウザ)) -->|127.0.0.1:8000| WEB[Web UI]
  subgraph C[Docker Compose]
    WEB --> CP[Control Plane]
    CP --> DW[dagster-webserver-ops]
    CP --> ME[Model editor]
    DW --> DC[dagster-code]
    DD[dagster-daemon] --> DC
    DW --> PG[(PostgreSQL)]
    DD --> PG
    DC --> PO[Polaris]
    ME --> PO
    PO --> PG
    DC --> RF[(RustFS)]
    ME --> RF
  end
```

## 基本

| 用語 | 意味 |
|---|---|
| イメージ | アプリケーションと実行環境をまとめたもの |
| コンテナ | イメージから起動した実行単位 |
| ボリューム | コンテナを削除しても残るデータの保存場所 |
| ネットワーク | コンテナ間の通信経路 |
| ヘルスチェック | サービスが正常に動作しているかの確認 |

設計では、次の点が重要です。

- **起動順序:** 依存先のサービスが正常になった後の起動
- **データの分離:** 残すべきデータのボリュームへの保存
- **公開範囲:** 外部に公開するポートの最小化
- **認証情報:** イメージや設定ファイルへの直接記述の禁止
- **バージョンの固定:** 同じ環境を再現するための指定

## morrow-glow での使われ方

| サービス | 役割 |
|---|---|
| PostgreSQL | Polaris と Dagster の管理情報の保存 |
| RustFS | データファイルの保存 |
| Polaris | Iceberg テーブルのカタログ |
| Dagster | 処理の実行管理 |
| Model editor | SQL の実行、モデルと指標の管理 |
| Control Plane | 各サービスを束ねる API |
| Web UI | 利用者向けの画面 |

公開するポートは Web UI の 1 つだけで、同じ PC からのアクセスのみを受け付けます。

## 試してみる

- **場所:** morrow-glow をクローンしたディレクトリ
- **データ:** 使用しない
- **影響:** なし（状態の確認のみ）

起動中に次のコマンドを実行し、各サービスの状態と設定を確認してください。

```sh
cargo run -q -p morrow-glow-cli -- status
cargo run -q -p morrow-glow-cli -- doctor
```

## 実装

[サービス構成の実装](../implement/compose.md)

## 公式ドキュメント

- [Docker Compose](https://docs.docker.com/compose/)
- [Kubernetes: Overview](https://kubernetes.io/docs/concepts/overview/)（Full 版で使用予定）
