# バックアップと復元

テーブルのデータに加え、保存したモデル、パイプライン、指標、グラフ、認証情報をまとめてバックアップできます。現在は開発者向けのスクリプトとして提供しています。

## 仕組み

バックアップは公開鍵で暗号化され、復元には対応する秘密鍵（identity ファイル）が必要です。**秘密鍵を失うと復元できません。** バックアップ対象の PC とは別の場所に保管してください。

## 手順

```sh
# 1. 鍵の作成（初回のみ）。秘密鍵の保存先には、別の媒体を指定
deployments/compose/scripts/backup.sh keygen /media/offline/morrow-glow-backup-identity.txt

# 2. バックアップの作成（保存先は、リポジトリの外にある既存のディレクトリ）
mkdir -p ~/morrow-glow-backups
deployments/compose/scripts/backup.sh create ~/morrow-glow-backups

# 3. 復元できることの確認（一時的な環境で実行され、稼働中の環境には影響しません）
deployments/compose/scripts/restore.sh --verify \
  --identity /media/offline/morrow-glow-backup-identity.txt \
  ~/morrow-glow-backups/ARCHIVE.tar.age
```

`ARCHIVE` は、作成されたファイルの名前に置き換えてください。

実際の復元は、データのない環境に対してのみ実行できます。復元後、自作のテーブルには、次回の実行まで再実行を促す警告が表示されます。

詳細: [Compose の README](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/README.md#backup-and-restore)（英語）
