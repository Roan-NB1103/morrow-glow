# Backup and restore

You can back up the tables together with your models, pipelines, metrics, charts and credentials. For now this is a script for developers.

## How it works

A backup is encrypted with a public key; restoring it needs the matching private key (the identity file). **Without the private key the backup cannot be restored.** Keep the key somewhere else than on the computer you back up.

## Steps

```sh
# 1. Once: make the key. Put the private key on another medium
deployments/compose/scripts/backup.sh keygen /media/offline/morrow-glow-backup-identity.txt

# 2. Make a backup in an existing directory outside the repository
mkdir -p ~/morrow-glow-backups
deployments/compose/scripts/backup.sh create ~/morrow-glow-backups

# 3. Check that it can be restored (in a temporary environment; the running one is not touched)
deployments/compose/scripts/restore.sh --verify \
  --identity /media/offline/morrow-glow-backup-identity.txt \
  ~/morrow-glow-backups/ARCHIVE.tar.age
```

Replace `ARCHIVE` with the name of the file that was made.

A real restore works only into an environment without data. Afterwards your own tables show a warning until you run them again.

More for developers: [the Compose README](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/README.md#backup-and-restore)
