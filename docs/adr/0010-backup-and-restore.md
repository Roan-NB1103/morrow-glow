# ADR-0010: Backup and restore of local state

- Status: Accepted (2026-12-15, the founder in the agent session, after the validation plan passed with #61; resource IDs are re-tested in W15, once the registry exists). The founder approved the five rules and the move from W15 to M2 on 2026-12-11, when merging #28. Tool chosen on 2026-12-13: B, `pg_dump` + `rclone copy` + `age`, as the comparison in `spikes/w7-backup-tools/` proposed (the founder's comment on #50, then #50 merged); the implementation PR fills in the upstream verification below.
- Date: 2026-12-11
- Deciders: founder
- Related: founder review of 2026-12-11; TM-C8 (data loss on a single device), TM-C9 (compromised user device); ADR-0007 (registry IDs minted once); D006 (Open Ontologies persistence, W8); D007 (authentication: the founder decided on 2026-12-11 that a central Team mode is a must for v1.0.0; ADR-0011, accepted on 2026-12-11 by merging #29); roadmap W15 "backup/restore smoke"

## Context

The founder pointed out on 2026-12-11 that a design closed to the network also concentrates everything on one device. If that device is attacked by another route, lost or broken, the data assets are lost at once.

Facts on `main` (12aae6e):

- All Playground state is in two Docker volumes on the user's device: `postgres-data` (the Polaris catalog) and `rustfs-data` (Iceberg metadata and data files).
- There is no backup command. The Compose README lists this as a known limitation.
- `reset.sh` deletes both volumes. It is a dry run unless `--yes` is given.
- The roadmap planned a "backup/restore smoke" only for W15 (moved to M2 by this record).
- Binding to `127.0.0.1` protects against attackers on the network. It does not protect against an attacker who controls the device (TM-C9), and it does nothing for availability (TM-C8).

What a loss would cost depends on the kind of data:

| Kind | Can it be rebuilt? |
|---|---|
| Code, configuration, pinned images | Yes: from git and the registries |
| Synthetic demo data | Yes: seeded generator (D005) |
| Definitions written by people: ontology changes, semantic contracts, dbt models | Only if they are files in git that were pushed |
| Registry state (W10): resource IDs, provenance, approvals | No. IDs are minted once and never derived from names (ADR-0007). A rebuilt registry gives everything new IDs, and every earlier reference breaks. |
| The user's own data (W13, bring your own data) | No |

## Decision

Five rules (approved by the founder on 2026-12-11):

1. **Definitions live as files in git.** Ontology changes, semantic contracts, dbt models and configuration are files in the user's repository. Pushing them to a remote gives a copy off the device, with history. D006 (W8) must keep the ontology exportable to files.
2. **State has a backup and a restore command.**
   - `backup` writes PostgreSQL (the Polaris catalog, and the registry from W10), the RustFS objects and what people saved in the model editor (since 2026-12-30, ADR-0026) to an encrypted archive.
   - `restore` loads such an archive into an empty Playground.
   - The archive also holds the Playground's secrets file. The Polaris root secret is fixed in the catalog at the first start, and the bootstrap job needs it on every start (`deployments/compose/README.md`, "Known limitations"). A restored catalog with a newly generated secrets file would therefore lock the bootstrap job out. The alternative, a restore that issues new credentials, is weighed in validation.
   - Order: catalog first, then objects. Iceberg metadata and data files are written once and never changed, so objects copied after the catalog dump are a superset of what the dump points to. Table maintenance that deletes files (snapshot expiry, compaction) is paused during a backup. The validation plan tests this.
3. **Off the device, and once out of reach.** The user chooses the target: an external disk, another machine or object storage. At least one copy must be out of the device's reach, offline or under a retention lock. A backup that stays connected to the device is encrypted by ransomware along with everything else.
4. **The key stays apart from the device.** Backups are encrypted, and the key is not stored next to them or only on the same device. Otherwise a stolen backup is a leak, and a lost device takes the key with it.
5. **A backup counts only if a restore was tested.** CI runs: back up, reset, restore. The result must have the same table metadata and the same resource IDs. Users get a `restore --verify` that restores into a throwaway project.

Host guidance (TM-C9) goes into the Compose README:

- use full-disk encryption and keep the OS updated;
- treat membership of the `docker` group as administrator rights;
- keep the secrets file `0600`;
- keep the backups and the key apart from the device.

Timing (founder decision 2026-12-11): M2 (W5–W7) instead of W15, and at the latest before the registry (W10) and before users load their own data (W13). The roadmap lists it in W7; W15 keeps a re-test with registry IDs and user data.

## Upstream verification

Done on 2026-12-13 for both candidates (`AGENTS.md` 3.3); the full comparison, restic included, is in [`spikes/w7-backup-tools/README.md`](../../spikes/w7-backup-tools/README.md). The founder chose tool chain B on 2026-12-13 (comment "Approval to plan B." on #50). The values below are for the chain the commands use.

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| Archive and encryption tool | B: `pg_dump` (custom format, from the PostgreSQL 18.7 image in `compose.yaml`) + rclone 1.76.1 + a `tar` with a manifest (`deployments/compose/backup/archive.py`) + age 1.4.0 | Spike README, "Results" and "Findings" (2026-12-13) |
| Pins | rclone image `rclone/rclone:1.76.1@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134` (multi-arch index); age release tarballs and binaries for linux-amd64 and linux-arm64 by SHA-256 in `deployments/compose/backup/age.sha256` | Binaries reproduced bit for bit from tag v1.4.0 (`27282b6f4feedd127d810e21e119d1ca61fcbadb`) with go1.27.0, `-trimpath`, `CGO_ENABLED=0` (2026-12-13); the release `.proof` asset was not checked |
| License (SPDX) | rclone MIT; age BSD-3-Clause (its dependencies BSD-3-Clause) | rclone image label `org.opencontainers.image.licenses` (2026-12-14) and `COPYING` in the Go module; age `LICENSE` in the release tarballs; `docs/dependencies/inventory.toml` |
| Encryption | age public-key encryption; `age-keygen` 1.4.0 makes post-quantum hybrid keys (ML-KEM-768 + X25519) by default. The device that makes backups holds only the public key | age 1.4.0 `age-keygen --help`; spike README "Upstream verification" |
| Telemetry / phone-home defaults | None found in rclone or age; age runs with `--network none`, rclone only on the project's internal network (no route out) | Keyword search of the module sources; runs without a route out (spike, 2026-12-13; commands, 2026-12-14) |
| Default credentials / bindings | None: one-shot containers, no port published; rclone uses the project's RustFS credentials from a `0600` config file mounted read-only | `deployments/compose/backup/lib.sh` |
| Security notices | rclone: 29 advisories, all fixed in 1.75.1 or earlier, none affects 1.76.1 (mostly server features, not used). age: GHSA-32gq-x56h-299c, fixed in 1.2.1 (Ubuntu 24.04's age 1.1.1 is affected, so it is not used) | GitHub Advisory Database, reviewed 2026-12-13 (spike README) |
| RustFS object listing and copy for a full mirror | `rclone copy rustfs: DIR` and back, then `rclone check --one-way`, on RustFS 1.0.7 | Spike and `deployments/compose/tests/backup-restore.sh` |

## Consequences

Positive:

- A lost or encrypted device no longer means lost data, provided the user keeps an off-device copy.
- Registry IDs survive a rebuild, so references stay valid.
- The same commands serve the central Team-mode deployment, which the founder made a must for v1.0.0 (D007, 2026-12-11); since ADR-0023 (2026-12-29) a must of the Full profile.

Negative and limitations:

- Users must choose a target and keep a key. The project cannot do this for them on a local device.
- Off-device backups send data out of the device. This is a deliberate, user-started outbound copy, not an open port. The archive must therefore be encrypted.
- Object storage in the cloud costs money. The founder decides before any project-run target exists.
- A consistent backup needs writes paused or ordered as in rule 2; a large store takes time to copy.

## Validation plan

Before Accepted:

- The candidate tools are verified (table above).
- On the Playground, all of the following pass:
  - back up, `reset.sh --yes`, restore;
  - `demo.events` loads the same metadata file;
  - the objects named by the catalog exist;
  - resource IDs are unchanged (once the registry exists);
  - the archive is unreadable without the key;
  - a restore into a non-empty project is refused;
  - a restore into a new project that has no secrets file of its own starts, and the bootstrap job and both principals sign in.
- Ordering test: commit to a table while a backup runs. Every table in the restored catalog must load.

Result on 2026-12-14 with tool chain B (`deployments/compose/tests/backup-restore.sh`, all checks passed; evidence in [`docs/progress/2026-12-14-backup-restore.md`](../progress/2026-12-14-backup-restore.md)). The founder accepted the record on 2026-12-15 in the agent session; the status line changes with the status PR (#53).

- Back up, `reset.sh --yes --secrets`, restore: passed. Every table, `demo.events` included, names the metadata file of the catalog dump, and the dlt ingestion finds the same rows and snapshots.
- The objects named by the catalog exist: passed (every current metadata file is among the restored objects; `rclone check --one-way`).
- Resource IDs: not applicable yet; the registry comes in W10 and the W15 re-test covers it.
- The archive is unreadable without the key: passed. No secret value and no catalog, Iceberg or Parquet string is in the archive; a wrong identity and one changed byte are refused before anything is created.
- A restore into a non-empty project is refused: passed (exit 2, nothing changed).
- A restore into a new project with no secrets file of its own starts: passed (`restore --verify`; the bootstrap job completes and both principals sign in).
- Ordering test: passed, with a finding. A commit during the backup, after the catalog dump, created a table; its files were in the archive but not in its catalog. Every table of the restored catalog loaded. But dlt registers a table from the last metadata file at its location when the catalog lacks it, so the next sync brought the table back and loaded its rows twice. The restore therefore deletes from the object store what no table of the restored catalog references: the files of tables the catalog does not name, and metadata files of the same or a later version than a table's current one. The archive keeps them. With that, the next sync gives the original's row counts. The founder accepted this restore rule on 2026-12-15 in the agent session.
- Found while implementing: age encrypts but does not sign, so anyone who has the recipient can make an archive that the identity decrypts. The restore limits what such an archive can do: the secrets file may hold only `MG_NAME=VALUE` lines with letters and digits as values, and comments; `pg_restore` runs as the database owner `polaris`, not a superuser. A crafted archive's catalog and objects would still become the Playground's data; restore only archives you made. The founder accepted both rules on 2026-12-15 in the agent session.

## Replacement path

The archive is a standard database dump plus object files, encrypted with a documented tool. Another tool can read or replace it. The commands are a thin wrapper over the chosen tool.
