# W7: backup and restore commands (ADR-0010, tool chain B)

- Date: 2026-12-14
- PR: [#61](https://github.com/Roan-NB1103/morrow-glow/pull/61) (draft), branch `claude/m2-backup-restore`, from `main` (independent)
- Milestone: M2 (approved), roadmap W7 ("backup/restore", moved from W15 by the founder on 2026-12-11)
- Decision records: [ADR-0010](../adr/0010-backup-and-restore.md) (five rules approved 2026-12-11 with #28; tool chain B, `pg_dump` + rclone + age, chosen by the founder on 2026-12-13 in a comment on #50). No new ADR. ADR-0010 stays Proposed: it becomes Accepted when the founder agrees that its validation plan passed (below).

## Acceptance test

ADR-0010's validation plan, on a Playground with Bronze loaded by the dlt ingestion:

1. Back up, `reset.sh --yes --secrets`, restore: the catalog names the same metadata file for every table, and the objects the catalog names exist.
2. The archive is unreadable without the key; a wrong key or one changed byte stops a restore before anything is created.
3. A restore into a non-empty project is refused and changes nothing.
4. A restore into a new project with no secrets file of its own starts; the bootstrap job runs and both catalog principals sign in (`restore --verify`, rule 5).
5. Ordering test: a commit while a backup runs; every table of the restored catalog loads.
6. No secret value or private key in any log or output; the device that makes backups holds only the public key (rule 4).

## Result

`deployments/compose/tests/backup-restore.sh`: **30 checks, all passed** (2026-12-14, commit `ef41fad`, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root; test project `mg-bkr-2463`; configuration `demo/generator/tests/small.toml`, split after day 5).

- **Unit tests** (`python3 -I -m unittest discover -s deployments/compose/backup/tests`): 35, all passed; they cover crafted archives (paths, links, duplicates, sizes, hashes, secrets-file lines) and the restore rule below.
- **Original:** Bronze loaded through day 5; 7 tables in the catalog (6 Bronze, `demo.events`).
- **Backup 1:** 109 files (107 objects, the secrets file, the catalog dump), 452,160 bytes before encryption. Encrypted archive `0600`, nothing else in the output directory, no staging file left. A control decrypts it and finds every marker (the 7 secret values, `polaris_schema`, `format-version`, `PAR1`, `bronze`); the encrypted archive contains none.
- **Backup 2 with a commit in between:** the test seam ran `ingest sync` between the catalog dump and the object copy; it loaded days 6 to 9 and created `bronze.raw_returns`. Archive: 195 files (193 objects), 880,299 bytes before encryption; the catalog moved on (8 tables).
- **Refusals:** restore into the running project: exit 2, the catalog unchanged. Wrong identity ("no identity matched any of the recipients"), one changed byte ("failed to decrypt and authenticate payload chunk"), the public key given as identity (exit 2) and the identity given as recipient: all refused, and no container, volume or network of a throwaway project left behind.
- **`restore --verify` of backup 1:** exit 0; 7 tables load and name restored metadata files; both principals sign in; nothing left behind; the original untouched.
- **Restore of backup 2 after `reset.sh --yes --secrets`:** exit 0. The catalog names, for all 7 tables, the metadata file of the catalog dump; the ingestion's status shows the same rows and snapshot per Bronze table as at the dump; `mg_writer` and `mg_reader` sign in with the restored secrets. A new `ingest sync` loads days 6 to 9 again, and every Bronze table then has the original's row count.
- No secret value or private key (9 values) in any of the 19 logs.

Runs 1 and 2 of the same day failed and led to the finding below; run 3 passed with a first version of the fix that compared metadata file names as text, run 4 with the version-number comparison (commit `0b1124d`), run 5 with the hardening below (commit `e4e0323`), run 6 (above) on the final commit; each of runs 3 to 6 passed all 30 checks; the first manual run found two script bugs (the age binaries were unpacked over their own directory; the recipient check expected only X25519 keys, but age 1.4.0 makes post-quantum keys by default).

## Finding: a restore must not put back what its catalog does not reference

Runs 1 and 2 failed one check: after the restore of backup 2 and a new sync, `bronze.raw_returns` had 26 rows instead of 13. The table was created by the commit during the backup, after the catalog dump, so its files were in the archive but not in its catalog. dlt (1.33.0, `dlt.common.libs.pyiceberg.evolve_table`) registers a table from the last metadata file at its location when the catalog lacks it; the sync after the restore therefore brought back the table with days 6 to 9 and loaded the same days again. ADR-0010's ordering test as written ("every table in the restored catalog must load") passed; the row check caught it.

Fix: after copying the objects back, `restore.sh` starts Polaris, lists the restored catalog's tables and deletes from RustFS what no table references (`backup/archive.py unreferenced`):

1. every file of a table directory (one with `metadata/*.json`) that no catalog table points to;
2. in a catalog table's `metadata/`, the other `.json` files of the same or a later version than its current metadata file.

The archive keeps everything; only the restored object store leaves these out. In the final run this left out 33 objects, among them every file of the table directory `warehouse/playground/bronze/raw_returns` (the per-file split was not recorded). This is a choice inside the approved plan B; the founder accepted it on 2026-12-15 in the agent session.

The founder also asked whether every table could be defined in the catalog in advance, so that a backup's catalog always names it. That would prevent this case, but not replace the rule: commits during a backup still leave later metadata and data files in tables the catalog names; tables that were not declared will still appear (a new source table, a new dbt model, a rename); and tables created ahead must match what dlt and dbt write, column for column. Declaring tables ahead is kept as a later improvement, next to the pipeline definitions as files (ADR-0012) and the registry; the restore rule stays as the safety net.

## Hardening: archives are not signed

age encryption keeps an archive secret but does not show who made it: anyone who has the recipient (the public key, kept on the machine that makes backups) can make an archive that the identity decrypts. Besides the manifest checks (regular files only, listed names only, sizes and SHA-256), two rules limit what a crafted archive can do on restore. They are security changes, listed for review below; the founder accepted rule 1 on 2026-12-15 in the agent session.

1. **Secrets file:** `archive.py` accepts `compose.env` only as ASCII `MG_NAME=VALUE` lines with letters and digits as values, and comments. A crafted archive therefore cannot put Compose variables (`COMPOSE_FILE`, `COMPOSE_PROJECT_NAME`), a port binding such as `0.0.0.0:9000` or shell syntax into the restored project's secrets file. `init-secrets.sh` writes only such lines (values from `tr -dc 'A-Za-z0-9'`). `backup.sh create` applies the same rule, so a hand-edited secrets file fails the backup, not a later restore.
2. **Catalog dump:** `restore.sh` runs `pg_restore` as `polaris`, the owner of the Polaris database and schema and not a superuser, over TCP with its password, with `--no-owner --no-privileges --exit-on-error` and a restore list without the `polaris_schema` SCHEMA entry (`polaris-db-setup` created the schema). Before, it ran as the superuser `postgres` with `--clean --if-exists`, so SQL in a crafted dump would have run with superuser rights (for example `COPY ... TO PROGRAM`, which runs commands in the PostgreSQL container).

Not covered: a crafted archive's catalog and objects still become the Playground's data. The README says to restore only archives you made.

## What changed

- `deployments/compose/scripts/backup.sh` (new): `keygen` and `create`.
- `deployments/compose/scripts/restore.sh` (new): restore into an empty project, or `--verify` into a throwaway one.
- `deployments/compose/backup/lib.sh` (new): shared helpers (project name as `reset.sh` reads it; age image from the pinned release; age and rclone containers; catalog calls as `mg_reader`).
- `deployments/compose/backup/archive.py` (new, standard library): manifest and tar, safe unpack, the secrets-file rule, the restore rule above. `backup/tests/test_archive.py`: unit tests, run by pre-commit (`backup-archive-tests`). `backup/ruff.toml` extends `demo/ruff.toml`.
- `deployments/compose/backup/age.sha256` and `Dockerfile.age` (new): age 1.4.0 release tarballs and binaries for linux-amd64 and linux-arm64; a `scratch` image built locally from the checked binaries.
- `deployments/compose/tests/backup-restore.sh` (new): the integration test above.
- `.github/workflows-pending/backup-restore.yml` (new): runs the unit tests and the integration test in CI once moved.
- `docs/dependencies/inventory.toml`: rclone 1.76.1 (image, MIT) and age 1.4.0 (release binaries, BSD-3-Clause).
- `docs/adr/0010-backup-and-restore.md`: upstream verification table filled in for tool chain B; validation results. Status unchanged (Proposed).
- `deployments/compose/README.md`: new section "Backup and restore" (commands, what is verified, host guidance for TM-C9, limitations); the "reset cannot be undone" limitation now points to it.

## Upstream checks

- age 1.4.0: release tarballs for linux-amd64 and linux-arm64 downloaded from GitHub and checked by SHA-256; both binaries reproduced bit for bit from tag v1.4.0 (`27282b6f4feedd127d810e21e119d1ca61fcbadb`) with go1.27.0, `-trimpath`, `CGO_ENABLED=0` (GOAMD64=v1 for amd64), 2026-12-13. The release's `.proof` asset was not checked. License BSD-3-Clause (`LICENSE` in the tarball). `age-keygen` 1.4.0 makes post-quantum hybrid keys (ML-KEM-768 + X25519) by default; the commands keep that default and also accept classic X25519 recipients.
- rclone 1.76.1: image `rclone/rclone:1.76.1@sha256:62dae32d…`, label `org.opencontainers.image.licenses=MIT` (inspected 2026-12-14). Advisories reviewed in the W7 spike (none affects 1.76.1; the server features are not used).

## Limitations

- A full copy every time; no incremental backup or deduplication.
- Plaintext is staged under `TMPDIR` (one full copy for a backup, two for a restore).
- Not backed up: the demo pipeline's run history (Dagster storage, dbt run directories), the landing files, the installed ingestion packages.
- No table maintenance deletes files yet; snapshot expiry or compaction must pause during a backup once they exist (ADR-0010 rule 2).
- Bucket settings are not copied; `lakehouse-bootstrap` creates the warehouse bucket again.
- Tested on Linux amd64 only; age is pinned for linux-arm64 too, but no arm64 run was made. Not tested with Docker Desktop.
- Off-device targets and retention locks (ADR-0010 rule 3) are the user's choice and are not tested here.
- The restore removes unreferenced objects from the new project's object store; a table that was dropped in the original (files left by Polaris) is not restored either.

## Waiting on the founder

- Review and merge this draft PR.
- Decide whether ADR-0010 becomes Accepted, given the results above (resource IDs are re-tested in W15).
- ~~Review the restore rule of the finding above~~ accepted by the founder on 2026-12-15 in the agent session (objects the restored catalog does not reference are not put back).
- Review the second security rule under "Hardening" (`pg_restore` without superuser rights). The first (secrets-file lines) was accepted by the founder on 2026-12-15 in the agent session.
- Move `.github/workflows-pending/backup-restore.yml` to `.github/workflows/` (agents cannot write there).
