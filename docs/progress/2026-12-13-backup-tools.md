# W7: backup tool verification and comparison (ADR-0010)

- Date: 2026-12-13
- PR: [#50](https://github.com/Roan-NB1103/morrow-glow/pull/50) (draft), branch `claude/m2-backup-tool-check`, independent of other open PRs
- Milestone: M2 (approved), roadmap W7, deliverable "backup/restore" (first part: the tool)
- Decision record: [ADR-0010](../adr/0010-backup-and-restore.md) (Proposed; the five rules approved on 2026-12-11, the tool open until verified)
- Spike: [`spikes/w7-backup-tools/`](../../spikes/w7-backup-tools/README.md)

## Acceptance test

ADR-0010 "Upstream verification" and the parts of its validation plan that do not need the product commands:

1. Each candidate (restic; `pg_dump` + `rclone copy` + age) is verified: pinned version, license, encryption, network and telemetry, append-only or write-once support, security advisories.
2. On the Playground, each candidate backs up, the original is deleted with `reset.sh --yes --secrets`, and the restore into a new project with no secrets file of its own gives the same metadata file for every table, the same ingestion state, and working sign-in for `mg_writer` and `mg_reader`.
3. The backups are unreadable without the key: no plaintext marker in any file; a wrong key is refused; a flipped byte is detected.
4. At least one way to keep a copy out of the device's reach is shown to work.
5. No secret value, password or private key appears in any log.

## Result

`spikes/w7-backup-tools/run.sh`: 25 checks, all passed (2026-12-13, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root). Items 1 to 5 hold for both candidates, except item 4, which was shown for restic only (an append-only server); for B it needs a write-once store, which is not tested.

## Findings

1. **Both candidates restore the Playground exactly**, in the order of ADR-0010 rule 2 (secrets, catalog, objects). PostgreSQL needs `pg_restore --clean --if-exists`, because the stack's database setup creates the schema first.
2. **Where the key lives is the main difference** (rule 4, threat TM-C9). restic needs its password on the device for every backup, and that password reads every backup. With age the device holds only the public key and cannot read its own backups.
3. **Ubuntu 24.04's age (1.1.1) is in the range of advisory GHSA-32gq-x56h-299c** (fixed in 1.2.1); its changelog shows only rebuilds. The spike builds age 1.4.0 with `go install`. age 1.4.0 makes post-quantum key pairs by default.
4. **rclone has 29 reviewed advisories**, all fixed in 1.75.1 or earlier; none affects the pinned 1.76.1. Most are in its server features. restic has none; age has the one above.
5. **Size:** restic deduplicates and compresses (389 KB for two backups of the small configuration); tar + age writes full copies (1.2 MB for the second backup alone).

## Proposal (waiting on the founder)

B: `pg_dump` + `rclone copy` + age 1.4.0 or later. The device never holds a key that reads the backups, and the archive is standard formats. The cost is a full copy per backup and the need for a write-once target. restic also passed every check; it fits better if deduplication matters more than key separation.

After the choice, the next part of the deliverable is the product's `backup` and `restore` commands with the CI restore test (rule 5), the refusal to restore into a non-empty project, and the ordering test.

## Evidence

```text
$ MG_INGEST_SITE=... spikes/w7-backup-tools/run.sh   # 2026-12-13
# Backup tool spike (projects mg-bk-9088, mg-bk-9088-a, mg-bk-9088-b; config small.toml, split after day 5)
# restic: restic 0.20.0 compiled with go1.27.4 on linux/amd64
# rclone: rclone v1.76.1
# age: v1.4.0
ok - original: stack up, Bronze loaded through day 5
ok - age: the recipient file on the device holds a public key only
ok - backup 1: exported and sealed with both candidates
ok - original: the remaining days loaded
ok - backup 2: exported and sealed with both candidates
# original catalog: 8 tables
ok - the markers occur in the plaintext staging directory (control)
ok - target a: no plaintext marker (a secret, catalog, Iceberg and Parquet strings) in any file
ok - target b: no plaintext marker (a secret, catalog, Iceberg and Parquet strings) in any file
ok - restic: a wrong password opens nothing
ok - age: the public key on the device cannot decrypt
ok - age: a wrong identity decrypts nothing
ok - restic check --read-data passes on the untouched repository
ok - restic check --read-data finds a flipped byte: 2 error lines
ok - age refuses an archive with a flipped byte
ok - restic through an append-only rclone server: forget --prune fails and no snapshot is removed
ok - original deleted: no volume and no secrets file left
ok - A (restic): restored into mg-bk-9088-a and started (15.8 s)
ok - A: the catalog names the same metadata file for every table (8 tables)
ok - A: the ingestion finds every batch loaded, with the same rows and snapshots as before
ok - A: mg_writer and mg_reader sign in with the restored secrets
ok - B (age): restored into mg-bk-9088-b and started (14.1 s)
ok - B: the catalog names the same metadata file for every table (8 tables)
ok - B: the ingestion finds every batch loaded, with the same rows and snapshots as before
ok - B: mg_writer and mg_reader sign in with the restored secrets
ok - no secret value, password or private key in any log (11 values, 14 logs)
# | | backup 1 | backup 2 |
# |---|---:|---:|
# | objects copied from RustFS | 107 | 193 |
# | export (pg_dump + rclone), s | 0.7 | 0.7 |
# | staging size, bytes | 452123 | 880434 |
# | A restic: time, s | 0.9 | 0.9 |
# | A restic: repository size after, bytes | 197412 | 389444 |
# | B age: time, s | 0.2 | 0.2 |
# | B age: archive size, bytes | 657163 | 1240987 |
# restore into a new project and start: A 15.8 s, B 14.1 s
# all checks passed
```

Earlier runs failed on the spike's own mistakes: a wrong argument to restic and a key directory the age container could not read (first run), then both restored projects publishing the same port (second run). All three were fixed. The second run used Ubuntu's age 1.1.1: it passed the same encryption and tamper checks, and its B restore stopped on the port clash.

## Waiting on the founder

- The tool choice (B as proposed, or A).
- Later, for the out-of-reach copy: whether a write-once target in the cloud (object storage with Object Lock) may cost money, or the guidance stays with local media.
