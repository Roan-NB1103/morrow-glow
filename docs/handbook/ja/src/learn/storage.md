# 2. 保存: RustFS、Iceberg、Polaris

## 目的

大量のデータを安価に保存しながら、データベースのテーブルのように扱えるようにする工程です。この構成を**レイクハウス**と呼びます。

## 全体の中での位置

すべてのレイヤーのテーブルを、この 3 つの技術で保存します。書き込むツールと読み取るツールが異なっても、同じテーブルを参照できます。

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  DLT[dlt] --> P
  DBT[dbt + DuckDB] --> P
  ME[Model editor] --> P
  P[Polaris<br/>テーブル名と所在]:::focus --> I[Iceberg<br/>ファイルの一覧]:::focus --> R[RustFS<br/>Parquet ファイル]:::focus
```

## 基本

レイクハウスは 3 つの層で構成されます。

| 層 | 役割 | 技術 |
|---|---|---|
| オブジェクトストレージ | ファイルの保存 | RustFS（S3 互換） |
| テーブル形式 | 複数のファイルを 1 つのテーブルとして管理 | Apache Iceberg |
| カタログ | テーブルの所在とアクセス権の管理 | Apache Polaris |

### Iceberg が解決する問題

ファイルを並べただけでは、書き込みの途中で読み取られたり、どのファイルが最新か分からなくなったりします。Iceberg は、テーブルを構成するファイルの一覧をメタデータとして管理し、次の機能を提供します。

- **トランザクション:** 書き込みは、すべて反映されるか、まったく反映されないかのどちらか
- **スナップショット:** 書き込みごとの状態を記録し、過去の状態を参照可能
- **スキーマ進化:** 既存のファイルを書き換えずにカラムを追加、変更

### カタログの役割

カタログは、テーブル名と最新のメタデータの場所を対応付けます。複数のエンジンが同じカタログを参照することで、dlt が書き込んだテーブルを DuckDB から読み取れます。

## morrow-glow での使われ方

- bronze、silver、gold のすべてのテーブルを Iceberg 形式で保存します。
- 処理ごとに権限を分けています。たとえば、Model editor のクエリは読み取り専用の権限で実行されます。
- Polaris の管理情報は PostgreSQL に保存します。

## 実装

[サービス構成の実装](../implement/compose.md)

## 公式ドキュメント

使用バージョン: RustFS 1.0.7、Apache Polaris 1.9.1

- [Iceberg documentation](https://iceberg.apache.org/docs/latest/)
- [Iceberg: Evolution](https://iceberg.apache.org/docs/latest/evolution)
- [Iceberg: Maintenance](https://iceberg.apache.org/docs/latest/maintenance/)
- [Iceberg table spec](https://iceberg.apache.org/spec)
- [Apache Polaris 1.9.1](https://polaris.apache.org/releases/1.9.1/)
- [Polaris と RustFS の構成例](https://polaris.apache.org/guides/rustfs)
- [RustFS documentation](https://docs.rustfs.com/)
