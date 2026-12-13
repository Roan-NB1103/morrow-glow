# Spike: backup tools for the Playground (W7)

Roadmap W7 deliverable "backup/restore" ([ADR-0010](../../docs/adr/0010-backup-and-restore.md)). ADR-0010 leaves the tool open until the candidates are verified: restic, or `pg_dump` + an S3 mirror + age. This spike verifies both on the Playground and compares them. **The choice is the founder's**; a proposal is at the end.

This is a throwaway experiment, not the product's `backup` and `restore` commands. Those come after the choice, with the CI restore test that ADR-0010 rule 5 asks for.

Results are from 2026-12-13: Docker Engine 29.9.3, Compose v5.7.1, linux/amd64, as root. 25 checks, all passed.

```sh
MG_INGEST_SITE=<packages from demo/ingestion/scripts/install-packages.sh> spikes/w7-backup-tools/run.sh
```

Needs docker with compose, python3 and Go 1.21 or later on the host (Go fetches the pinned toolchain to build age). `MG_BK_LOGS=DIR` keeps the tools' logs (step 8 checks them for secrets).

## What it does

1. **Starts a throwaway Playground** (`deployments/compose/`) with generated secrets and loads days 1 to 5 of the small synthetic configuration (`demo/generator/tests/small.toml`) into Bronze with the ingestion.
2. **Keys.** A: a random restic password. B: an age key pair (`age-keygen` defaults). Only B's public key (the recipient) stays in the keys directory that the backup reads; the private key (the identity) goes to a separate directory that stands for "off the device".
3. **Backs up twice**: after day 5, and again after the remaining days. Each backup first exports into a staging directory:
   - `pg_dump -Fc -n polaris_schema` of the Polaris database;
   - `rclone copy` of every RustFS bucket, run on the stack's internal network (no route out);
   - the secrets file (ADR-0010 rule 2: the Polaris root secret is fixed in the catalog at the first start).

   Then it seals the staging directory with each candidate:
   - **A, restic:** `restic backup` into a repository (deduplicated, compressed, encrypted with the password);
   - **B, tar + age:** one `tar` archive per backup, encrypted to the age public key.
4. **Checks the encryption.**
   - Five markers (a generated secret, the catalog's schema name, Iceberg and Parquet strings, the dataset name) occur in the plain staging directory (control) and in no file of either target.
   - restic with a wrong password opens nothing.
   - age cannot decrypt with the public key, nor with another identity.
   - One flipped byte: `restic check --read-data` reports it (the untouched repository passes the same check), and age refuses to decrypt the archive.
5. **Append-only target for A.** restic talks to `rclone serve restic --append-only` on a separate internal network. `restic forget --keep-last 1 --prune`, as an attacker who holds the password would run it, must fail and leave every snapshot.
6. **Deletes the original**: `reset.sh --yes --secrets` removes both data volumes and the secrets file.
7. **Restores each candidate** into a new Compose project that has no secrets file of its own, in the order of ADR-0010 rule 2: secrets file, then PostgreSQL (`pg_restore --clean --if-exists` after the stack's own database setup), then the objects, then the stack. Each restore must give:
   - the same `metadata-location` for every table in the catalog (read as `mg_reader`);
   - the same result from the ingestion's own status check: every batch loaded, the same row counts and snapshot IDs per table;
   - working sign-in for `mg_writer` and `mg_reader` with the restored secrets.

8. **Checks the logs**: none of the 11 generated values (the seven in the secrets file, both restic passwords, both age private keys) appears in any of the 14 logs.

It removes its projects, volumes, networks and files at the end.

All restic and age commands run with `--network none`, as the invoking user, with all capabilities dropped. rclone runs on the stack's internal network or the backup network, both with no route out. Every step worked without network access.

## Results

| Check | A: restic | B: tar + age |
|---|---|---|
| No plaintext marker in the target | ok | ok |
| Wrong key refused | ok: wrong password | ok: public key and a wrong identity |
| Flipped byte detected | ok: `restic check --read-data`, "ciphertext verification failed" | ok: "failed to decrypt and authenticate payload chunk" |
| Deletion refused by an append-only target | ok: through `rclone serve restic --append-only` (HTTP 403 on the snapshot) | not tested: needs a write-once store (see below) |
| Restore into a new project, then start | ok, 15.8 s | ok, 14.1 s |
| Same metadata file for all 8 tables | ok | ok |
| Ingestion status: every batch, same rows and snapshots | ok | ok |
| `mg_writer` and `mg_reader` sign in | ok | ok |

| Size and time (small configuration) | Backup 1 (day 5) | Backup 2 (all days) |
|---|---:|---:|
| Objects copied from RustFS | 107 | 193 |
| Export (`pg_dump` + `rclone copy`), s | 0.7 | 0.7 |
| Staging directory, bytes | 452,123 | 880,434 |
| A: `restic backup`, s | 0.9 | 0.9 |
| A: repository size after the backup, bytes | 197,412 | 389,444 |
| B: `tar` + `age`, s | 0.2 | 0.2 |
| B: this backup's archive, bytes | 657,163 | 1,240,987 |

A's repository holds both backups in 389 KB: restic compresses and stores only what changed. B writes a full archive every time: 1.9 MB for the two. `tar` pads each of the 193 files to 512-byte blocks, which is why an archive is larger than the staging directory.

## Upstream verification

Checked on 2026-12-13 (`AGENTS.md` rule 2).

| Item | restic | rclone (used by both) | age |
|---|---|---|---|
| Version and image | 0.20.0, `restic/restic@sha256:c907f4b76cf63e41517573a37b0319ff78b83db524aac3401a1cf54521d8f2a4` (built 2026-11-19), runs as root unless told otherwise | v1.76.1, `rclone/rclone@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134` (built 2026-12-09), runs as root unless told otherwise | v1.4.0, built with `go install` and toolchain go1.27.5 into a `scratch` image (17.7 MB) |
| License | BSD-2-Clause (`LICENSE` in the Go module zip from proxy.golang.org) | MIT (`COPYING` in the Go module zip) | BSD-3-Clause; its dependencies `filippo.io/hpke`, `nistec`, `edwards25519` and `golang.org/x/crypto`, `sys`, `term` are BSD-3-Clause (their `LICENSE` files) |
| Encryption | Symmetric: a password unlocks the repository's master key. Data is encrypted with AES-256 in counter mode and authenticated with Poly1305-AES (restic `doc/design.rst`). No public-key mode in its documentation | none of its own here (rclone's `crypt` backend is not used) | Public-key. `age-keygen` 1.4.0 makes a hybrid post-quantum key pair by default (ML-KEM-768 with X25519, recipient `age1pq1…`), which this run used; 1.4.0 warns about the older X25519-only keys. The payload is encrypted and authenticated in 64 KiB chunks, with the ChaCha20 cipher and the Poly1305 authenticator (`internal/stream`) |
| Network and telemetry | no telemetry code found (keyword search of the module source); worked with `--network none`. The official image includes `self-update`, which runs only when invoked | no telemetry code found (same search); worked with no route out. Has `selfupdate`, only when invoked | no network code in the commands used; worked with `--network none` |
| Append-only or write-once | `rest-server --append-only` or `rclone serve restic --append-only` (restic `doc/060_forget.rst`); tested with rclone | serves restic's append-only mode | none of its own; needs a write-once target (S3 Object Lock, removable media) |
| Security advisories (GitHub Advisory Database, Go, reviewed) | none | 29, all fixed in 1.75.1 or earlier; none affects 1.76.1. Most are in server features (`rcd`, `serve s3`, `serve restic`, FTP, SFTP); two concern `serve restic` (GHSA-fqj9-69pf-6pjg, GHSA-45pq-889g-fcgh), fixed in 1.74.4 and 1.75.0 | one, GHSA-32gq-x56h-299c (plugin names can run a binary), fixed in 1.2.1 |
| Readable without the tool | needs restic (open, documented repository format) | — | standard formats: a PostgreSQL custom dump and object files in a `tar`, decrypted with any age implementation |

The advisory lookups used the GitHub Advisory Database through Firecrawl's Alexandria catalogue (provider `github-com`, capability `repositories/search_advisories`), because this session cannot reach `api.osv.dev` or GitHub's global advisory API.

## Findings

1. **Both candidates restore the Playground exactly.** After deleting the volumes and the secrets file, each restore gives the same table metadata, the same ingestion state and working sign-in. The order of ADR-0010 rule 2 (secrets, catalog, objects) works. PostgreSQL needs `pg_restore --clean --if-exists`, because the stack's database setup creates the schema before the restore.
2. **Where the key lives is the main difference** (ADR-0010 rule 4, threat TM-C9).
   - With restic, the device that makes the backups must hold the password, and the password opens every backup. Whoever controls the device can read all backups.
   - With age, the device holds only the public key. It can make backups but cannot read them; the private key is needed only to restore.
3. **Ubuntu's age is too old.** Ubuntu 24.04 ships age 1.1.1 (`1.1.1-1ubuntu0.24.04.3`). Its changelog shows only rebuilds for Go updates, so it is still in the range of GHSA-32gq-x56h-299c. An earlier run of this spike used it; this run builds 1.4.0, which also makes post-quantum key pairs by default. The product must not take age from that package.
4. **Out of reach differs by design** (ADR-0010 rule 3).
   - restic: an append-only server refused deletion even with the password. The server must run somewhere the device cannot administer, or the protection is gone.
   - B: each backup is one file, so any write-once store works (S3 Object Lock, a disk that is unplugged). Not tested here; it needs an object store with Object Lock, which is the founder's decision (cost) unless it is local.
5. **Size.** restic deduplicates and compresses; B writes full copies. At the Playground's size this does not matter. For a large store, B's full copies cost space and time each run.

## Not covered by this spike

- The ADR-0010 checks that belong to the product commands: a restore into a non-empty project must be refused; `restore --verify`; the ordering test (a commit while a backup runs).
- Resource IDs: the registry does not exist yet (W10).
- A real off-device target. Both targets here are directories on the same machine.
- Object Lock on an object store.
- Large stores: times are for the small configuration only.

## Proposal (for the founder's decision)

**B: `pg_dump` + `rclone copy` + age 1.4.0 or later**, for two reasons:

- the device never holds a key that reads the backups (rule 4);
- the archive is standard formats that other tools can read (ADR-0010 "Replacement path").

The cost is a full copy per backup, and the out-of-reach copy needs a write-once target instead of an append-only server. If deduplication matters more than key separation, A (restic) also passed every check.

The product commands would pin rclone 1.76.1 and age 1.4.0, and add the checks listed above to CI.
