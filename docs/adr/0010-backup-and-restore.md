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
   - `backup` writes PostgreSQL (the Polaris catalog, and the registry from W10) and the RustFS objects to an encrypted archive.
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

Not done yet. The candidates must be verified before a choice is made (`AGENTS.md` rule 2): version, licence, maintenance, encryption format, S3 support, append-only or immutable modes.

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| Archive and encryption tool | Candidates: restic; `pg_dump` + an S3 mirror + age | To verify |
| License (SPDX) | To verify per candidate | — |
| Telemetry / phone-home defaults | To verify | — |
| Default credentials / bindings | None expected: the tool runs as a one-shot job on the internal network | — |
| Security notices | To verify | — |
| RustFS object listing and copy for a full mirror | To measure on RustFS 1.0.7 | — |

## Consequences

Positive:

- A lost or encrypted device no longer means lost data, provided the user keeps an off-device copy.
- Registry IDs survive a rebuild, so references stay valid.
- The same commands serve the central Team-mode deployment, which the founder made a must for v1.0.0 (D007, 2026-12-11).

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

## Replacement path

The archive is a standard database dump plus object files, encrypted with a documented tool. Another tool can read or replace it. The commands are a thin wrapper over the chosen tool.
