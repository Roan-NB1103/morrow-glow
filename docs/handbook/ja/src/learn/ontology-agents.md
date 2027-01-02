# 11. オントロジーと AI エージェント連携

> MCP による AI エージェント連携は、v0.2.0 で提供予定です。オントロジー画面はプレビュー版を利用できます。

## 目的

テーブル名やカラム名だけでは、データの業務上の意味は伝わりません。オントロジーは、業務概念とその関係を、人とプログラムの両方が解釈できる形で記述します。AI エージェントにデータを使わせる場合も、意味の定義が正確な回答の土台になります。

## 全体の中での位置

オントロジーは、業務概念と gold のテーブルを対応付けます。

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  T[オントロジーの定義<br/>retail.ttl] --> O[Open Ontologies<br/>読み込み・推論・検査]:::focus
  O --> CP[Control Plane<br/>テーブルとの対応を確認] --> S[Ontology 画面]
  G[(gold のカラム情報)] --> CP
  CP -. "v0.2.0 で予定" .-> A[MCP<br/>AI エージェント]
```

## 基本

### オントロジー

| 用語 | 意味 | 例 |
|---|---|---|
| クラス | 業務概念 | 注文明細、店舗 |
| プロパティ | 概念の属性や、概念同士の関係 | 「注文明細は商品を参照する」 |
| RDF | 情報を「主語・述語・目的語」で表す形式 | |
| OWL | クラスや関係を定義する語彙 | |
| SHACL | データが満たすべき条件を記述する言語 | |

指標の計算方法を定義する[セマンティックレイヤー](semantic-layer.md)に対し、オントロジーは概念の意味と関係を定義します。

### MCP

MCP（Model Context Protocol）は、AI アプリケーションを外部のデータやツールに接続するための標準規格です。データを公開する際は、次の点に注意します。

- 読み取り専用での提供と、利用できる操作の限定
- 返す行数と処理時間の上限設定
- 誰が何を参照したかの記録
- データに含まれる文章が AI への指示として扱われることの防止

## morrow-glow での使われ方

- 小売業を例にしたオントロジーを用意し、クラスとテーブルの対応を検査しています。
- MCP は読み取り専用で提供する計画です。[Agent audit](../guide/agent-ontology.md) には、現在サンプルデータを表示しています。

## 公式ドキュメント

- [RDF 1.1 Primer（W3C）](https://www.w3.org/TR/rdf11-primer/)
- [SHACL（W3C）](https://www.w3.org/TR/shacl/)
- [Model Context Protocol](https://modelcontextprotocol.io/docs/getting-started/intro)
