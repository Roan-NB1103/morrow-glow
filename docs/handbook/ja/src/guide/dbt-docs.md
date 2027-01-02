# dbt docs の見方

dbt docs は、dbt がプロジェクトの内容から自動生成するドキュメントサイトです。モデルの説明、カラム、SQL、テスト、依存関係を、ブラウザで確認できます。

> このページは、2027 年 1 月時点で morrow-glow が使用している **dbt-oss 2.0.15** の画面（dbt Docs v2）に基づきます。dbt のバージョンが異なると、画面の構成や名称が変わる場合があります。最新の情報は[公式ドキュメント](#公式ドキュメント)を参照してください。

## 開き方

左メニューの **dbt docs**（opens in a new tab）を選択します。別のタブで開くため、morrow-glow の画面はそのまま残ります。

ドキュメントは `morrow-glow up` の実行時に生成されます。その後は、パイプラインの実行が終わるたび、またはモデルを保存・削除するたびに、自動で作り直されます。反映には十数秒かかることがあります。開いたままのタブは自動では更新されないため、ブラウザで再読み込みしてください。

## 画面の構成

![fct_order_items のページ。左に資産の一覧、右に説明とリネージ](../../../images/dbt-docs-model.png)

| 場所 | 内容 |
|---|---|
| 上部の検索欄 | 名前による検索。入力後に Enter キーで確定 |
| 左の **Assets** | モデル、ソース、テスト、指標などの種類別の一覧 |
| 左の **Files** | プロジェクトのフォルダー構成に沿った一覧 |
| 左の **Filter** | 種類、実体化の方法、パッケージなどによる絞り込み |
| 左下の **Light** / **Dark** / **System** | 表示テーマの切り替え |

最初に見る項目は、次の 3 つです。

- **Models:** silver と gold のテーブルを作る SQL。自作のモデルも表示されます。
- **Sources:** dbt の外部で作成され、dbt が読み取るテーブル。morrow-glow では bronze が該当します。
- **Metrics:** `total_revenue` などの指標の定義

## モデルのページ

一覧からモデルを選択すると、4 つのタブで詳細を確認できます。

| タブ | 確認できる内容 |
|---|---|
| **General** | 説明、リネージ、作成先のテーブル名（**Relation**）、上流（**Depends on**）と下流（**Referenced by**） |
| **Code** | モデルの SQL。`ref()` などの dbt の記法を含む、変換前の状態 |
| **Columns** | カラムの名前、型、説明 |
| **Config** | 実体化の方法、更新の方式、一意キーなどの設定 |

説明やカラムの情報は、dbt の YAML ファイルに書いた内容がそのまま表示されます。ドキュメントを別に管理する必要がなく、コードと説明のずれを防ぎやすい点が dbt の利点です。

## リネージ

モデルのページでは、直接の上流と下流が図で表示されます。**Expand** を選択すると、全画面に広がります。

![fct_order_items の上流を、ソースまで表示したリネージ](../../../images/dbt-docs-lineage.png)

| 操作 | 動作 |
|---|---|
| モデル名の左の **1+** | 上流をたどる段数の変更（**1+**、**3+**、**6+**、**max+**） |
| モデル名の右の **+1** | 下流をたどる段数の変更 |
| テーブルの選択 | 右側に、説明、カラム、関連するテストなどを表示 |
| **Lenses** | 種類、実体化の方法、レイヤーによる色分けの切り替え |

### morrow-glow の Lineage 画面との使い分け

| 目的 | 適した画面 |
|---|---|
| bronze から gold までの全体像の把握 | [Lineage](catalog-lineage.md#lineage) |
| 特定のモデルの前後関係と、SQL やカラムの説明の確認 | dbt docs |

### カラムリネージ

カラム単位の依存関係は表示されません。dbt Docs v2 自体はカラムリネージに対応していますが、必要な解析機能が、morrow-glow で使用しているオープンソース版（dbt-oss 2.0.15）には含まれていないためです。

## 試してみる

- **場所:** morrow-glow の左メニュー **dbt docs**
- **データ:** morrow-glow のデモデータ
- **影響:** なし（参照のみ）

1. 検索欄に `fct_order_items` と入力し、Enter キーを押します。結果にはテストなども並ぶため、種類が **Model** の `fct_order_items` を開きます。
2. **Code** で、`ref()` を使って参照しているモデルを確認します。
3. **General** に戻り、**Code** で見つけたモデルが、リネージの左側に並んでいることを確認します。
4. **Expand** を選択し、モデル名の左の **1+** を **max+** に変更して、bronze までたどります。

## 補足

- **画面のデザイン:** dbt 標準の画面をそのまま表示するため、配色や操作は morrow-glow と異なります。
- **Upgrade の表示:** dbt 社の有償サービスの案内です。morrow-glow の利用には必要ありません。
- **Try running のコマンド:** dbt を直接操作する場合のコマンドです。morrow-glow では自動で実行されるため、操作は不要です。
- **外部との通信:** ページの表示に必要なファイルは、すべて morrow-glow から配信されます。インターネットに接続していなくても表示できます。

## 公式ドキュメント

使用バージョン: dbt-oss 2.0.15

- [View documentation](https://docs.getdbt.com/docs/build/view-documentation)
- [dbt docs commands](https://docs.getdbt.com/reference/commands/cmd-docs)
- [Documentation](https://docs.getdbt.com/docs/build/documentation)（説明の書き方）
- [Column-level lineage](https://docs.getdbt.com/docs/explore/column-level-lineage)
