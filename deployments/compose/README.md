# Playground Compose stack: PostgreSQL, RustFS and Apache Polaris

Status: **M1 / Week 3.** This directory starts the registry database (PostgreSQL), the object store (RustFS) and the Iceberg REST catalog (Apache Polaris 1.9.1, catalog state in PostgreSQL) of the Playground profile. A one-shot job creates the warehouse bucket, the catalog `playground`, a writer and a reader principal, and one empty synthetic demo table (`demo.events`). Nothing writes table data yet, and nothing else of the platform runs: the Iceberg writer waits on the founder's decision D003 (ADR-0006, proposed), DuckDB follows in W4. [`doctor`](../../apps/cli/README.md) checks a running stack; the CLI `init`/`up` commands are planned.

What "verified" means below: checked by [`scripts/smoke-test.sh`](scripts/smoke-test.sh) on Linux amd64 with Docker Engine 29.9.3 and Docker Compose v5.7.1 (2026-12-10; Polaris on 2026-12-11; 88 checks with the lakehouse bootstrap on 2026-12-11). The arm64 images exist but are not tested yet.

## Use

Users start the whole product, this stack included, with `morrow-glow up` ([CLI](../../apps/cli/README.md)): it runs the steps below, builds the images (`scripts/images.sh`: `morrow-glow` for the Control Plane and the web UI, `morrow-glow-dagster` for Dagster's daemon and webservers, `morrow-glow-pipeline` for the code location with dbt and dlt), starts every service and publishes one port, the web UI's on `127.0.0.1:8000`. The commands below are for developers and tests; `scripts/compose.sh` adds `compose.dev.yaml`, which publishes RustFS's S3 port on loopback for the host-side tools.

Prerequisites: Docker Engine with the Compose and Buildx plugins; `curl` for the smoke test.

```sh
deployments/compose/scripts/init-secrets.sh          # random credentials, git-ignored; adds missing ones to an existing file
deployments/compose/scripts/compose.sh up -d --wait  # start; returns when every service is healthy and the Polaris jobs have completed
deployments/compose/scripts/compose.sh wait lakehouse-bootstrap  # then wait for the lakehouse bootstrap; exits with its exit code
deployments/compose/scripts/health.sh                # one line per service; exit 0 only if all are healthy
deployments/compose/scripts/compose.sh down          # stop; data volumes are kept
deployments/compose/scripts/reset.sh                 # dry run: lists what a reset would delete
deployments/compose/scripts/reset.sh --yes           # DELETE all data; credentials are kept
deployments/compose/scripts/reset.sh --yes --secrets # also delete the credentials (run init-secrets.sh again)
deployments/compose/scripts/smoke-test.sh            # acceptance test in a separate, throwaway project, about 2 min
```

`compose.sh` is `docker compose` with this directory's `compose.yaml`, the shared constants in `config/defaults.env` (ports inside the containers, container user ids; ADR-0022) and the generated secrets file; any `docker compose` subcommand works. A plain `docker compose` without `--env-file config/defaults.env` stops with the name of the first missing value.

**Upgrading an existing Playground:** run `init-secrets.sh` again before `up`. It keeps every value in `secrets/compose.env` and adds the ones it lacks (in M1: the Polaris root, writer and reader secrets); without them Compose refuses to start and names the missing variable. The data volumes are kept.

**Why two commands to start:** `up -d --wait` waits for health checks and for jobs that a service depends on, but returns while `lakehouse-bootstrap` is still running, because no service depends on it yet (it returned after 13 s with the job still running, Compose v5.7.1). A health check on the job does not help: with one, `--wait` reports failure even when the job exits with code 0. `compose wait` blocks until the job has stopped and returns its exit code. From W4 the query services will depend on the job (`service_completed_successfully`), and `up -d --wait` alone will be enough; the CLI's planned `up` will do both.

| Service | Reach it at | Credentials |
|---|---|---|
| RustFS S3 API | For developers and tests: `http://127.0.0.1:9000` through `scripts/compose.sh`, which adds `compose.dev.yaml` (`MG_RUSTFS_S3_PORT` changes the port); `morrow-glow up` publishes no S3 port. From containers: `http://rustfs:9000`, path-style addressing | `MG_RUSTFS_ACCESS_KEY` / `MG_RUSTFS_SECRET_KEY` in `secrets/compose.env` |
| PostgreSQL | No published port. `scripts/compose.sh exec postgres psql -U postgres` (Unix socket, peer authentication); services on the internal network use TCP with the password | `MG_POSTGRES_PASSWORD` in `secrets/compose.env` |
| Polaris Iceberg REST catalog and management API | No published port: `http://polaris:8181` from containers on the internal network (`/api/catalog`, `/api/management/v1`); health on `8182` (`/q/health`). A client on the host has no access yet: the W3 writer and the W4 DuckDB integration decide how clients reach it | Realm `POLARIS`. Principal `root`, client secret `MG_POLARIS_ROOT_SECRET` (administration only). Principals `mg_writer` and `mg_reader` for catalog clients: client ID = principal name, client secrets `MG_POLARIS_WRITER_SECRET` and `MG_POLARIS_READER_SECRET`. All in `secrets/compose.env`; OAuth client credentials at `/api/catalog/v1/oauth/tokens` with scope `PRINCIPAL_ROLE:ALL` |

Three one-shot jobs run on every `up` and then exit (`docker compose ps -a` lists them as `exited (0)`). Polaris starts after the first two; the third starts once Polaris is healthy:

| Job | What it does |
|---|---|
| `polaris-db-setup` | With the PostgreSQL superuser password: creates role `polaris` (no superuser, role, database or replication rights), database `polaris` (connect only for that role) and schema `polaris_schema` owned by it, and sets the role's password from `MG_POLARIS_DB_PASSWORD`. Idempotent. Script: [`polaris/db-setup.sh`](polaris/db-setup.sh) |
| `polaris-bootstrap` | Apache Polaris admin tool: bootstraps realm `POLARIS` with principal `root` and the secret `MG_POLARIS_ROOT_SECRET`. A realm that exists is skipped, so the root secret is fixed at the first start |
| `lakehouse-bootstrap` | Creates what is missing of the lakehouse (see below) and checks that what exists has not been widened. Runs in the RustFS image as uid 10001. Script: [`lakehouse/bootstrap.sh`](lakehouse/bootstrap.sh) |

### Lakehouse bootstrap

On every start `lakehouse-bootstrap` creates what is missing, and leaves what exists as it is:

| Object | Definition |
|---|---|
| RustFS bucket | `warehouse` |
| Polaris catalog | `playground`, internal, base location `s3://warehouse/playground`, S3 endpoint `http://rustfs:9000` (path-style, port `MG_RUSTFS_S3_CONTAINER_PORT` and region `MG_RUSTFS_REGION` of `config/defaults.env`), **credential vending off** (`stsUnavailable: true`) |
| Catalog role and principal role `writer` | Catalog-level grants `NAMESPACE_CREATE`, `NAMESPACE_LIST`, `NAMESPACE_READ_PROPERTIES`, `TABLE_CREATE`, `TABLE_LIST`, `TABLE_READ_PROPERTIES`, `TABLE_WRITE_PROPERTIES`, `TABLE_READ_DATA`, `TABLE_WRITE_DATA` |
| Catalog role and principal role `reader` | Catalog-level grants `NAMESPACE_LIST`, `NAMESPACE_READ_PROPERTIES`, `TABLE_LIST`, `TABLE_READ_PROPERTIES`, `TABLE_READ_DATA` |
| Principals `mg_writer`, `mg_reader` | One principal role each (`writer`, `reader`). Client ID = principal name; the client secret is set from `MG_POLARIS_WRITER_SECRET` / `MG_POLARIS_READER_SECRET` on every run, so a new value takes effect at the next `up` |
| RustFS user for reading | For services that only query (TM-E6): access key `MG_RUSTFS_READER_ACCESS_KEY`, secret `MG_RUSTFS_READER_SECRET_KEY`, policy `warehouse-read`: `s3:GetObject` on the bucket `warehouse`, nothing else. Its policy and secret are set on every run |
| Namespaces and tables | One per file [`lakehouse/tables/<namespace>.<table>.json`](lakehouse/tables/): an Iceberg REST `CreateTableRequest` without `name`. Today one file: `demo.events` (`event_id` long, `occurred_at` timestamptz, `kind` string; partitioned by day of `occurred_at`; format version 2; synthetic, holds no rows) |

Neither role can drop a table or namespace, change grants or manage the catalog; that stays with `root`. A client of the catalog authenticates as `mg_writer` or `mg_reader`, and reads and writes the files in RustFS with its own storage credentials: the catalog hands out none.

The job stops with exit 1 and names the difference (**drift**) when what exists gives more access than this definition: credential vending on, another base location, an extra grant on a role, or an extra role on a principal or principal role. It never removes anything itself: revoke the extra grant (as `root`: a `POST` with the grant to `/api/management/v1/catalogs/playground/catalog-roles/<role>/grants`) or reset the Playground. A change to an existing table file has no effect on an existing table (no schema migration).

Secrets and tokens reach `curl` only through a config on stdin, never a command line, the environment or the log; the responses that repeat a principal's secret are dropped unread. The job runs in the RustFS image because the curl of the Polaris image (7.76.1) cannot sign requests to RustFS: it sends no `x-amz-content-sha256` header, and with the header added by hand the signature does not match; the RustFS image has curl 8.23.0 and jq.

The Polaris containers read their credentials from the secret files through [`polaris/run.sh`](polaris/run.sh), which sets them for the Java process only: Polaris takes them from environment variables, and variables set in `compose.yaml` would be visible in `docker inspect`. The bootstrap credentials reach the admin tool through a pipe.

## Health and reset

| Command | What it does | Verified |
|---|---|---|
| Container health checks | PostgreSQL: `pg_isready` over TCP (on the first start a temporary server answers on the Unix socket only). RustFS: `GET /health/ready` on its S3 port. Polaris: `GET /q/health` on its management port. While a service starts, probes run every second (up to 60 s; Polaris 120 s) and failures do not count; afterwards every 5 s, and three failures in a row (about 25 s) mark it `unhealthy`. The one-shot jobs have no health check: they must exit with code 0 | Smoke test: every service except the jobs defines a health check; the three services frozen with `SIGSTOP` are marked unhealthy within 60 s and healthy again after `SIGCONT` |
| `scripts/health.sh [--wait SECONDS]` | Prints `SERVICE STATE HEALTH` for every service in `compose.yaml`; a job (label `morrow-glow.role=job`) shows `exited completed` when it exited with code 0. Exit 0 only if every service is running and healthy and every job completed, 1 otherwise (missing, stopped, starting, unhealthy, a job failed or not finished) | Smoke test: exit 0 when healthy with the three jobs `completed`, 1 with the three services named when frozen, 1 when the services are missing, 0 after recovery with `--wait` |
| `scripts/reset.sh` | Without `--yes`: lists the project's containers, volumes and networks and changes nothing. With `--yes`: `down --volumes --remove-orphans`, then removes what is still labelled with the project (containers, volumes and networks that overlay files such as the Dagster profile added, which `down` does not know), then checks that nothing is left. `--secrets` also deletes the secrets file. Only this Compose project is touched, and it works without the secrets file. The Polaris catalog lives in the PostgreSQL volume and goes with it | Smoke test: the dry run keeps data and lists an overlay's volume too; `--yes` removes containers and volumes, the overlay's included, the restarted stack is empty (no object; only the catalog `playground` that `lakehouse-bootstrap` creates again) and the kept PostgreSQL password and Polaris root secret still work; `--secrets` removes the file |
| Restart with data | `compose.sh down` then `up -d --wait`: containers are recreated, volumes kept | Smoke test: a Polaris catalog survives, the root secret still works, and the bootstrap job reports the realm as already bootstrapped; `lakehouse-bootstrap` creates nothing; `demo.events` loads with the same metadata file, a property committed before the restart is still there, and the metadata file is still in RustFS |

`compose.sh up -d --wait` already waits for the health checks; `health.sh` is for checking a running stack later.

## Backup and restore

The Playground's state is the Polaris catalog in PostgreSQL, the objects in RustFS, the secrets file, and what people saved in the model editor (SQL, keys and pipelines; the dbt models are made from these again). `scripts/backup.sh` writes all four into one archive, encrypted with [age](https://github.com/FiloSottile/age) 1.4.0 to a public key; `scripts/restore.sh` loads such an archive into an empty project ([ADR-0010](../../docs/adr/0010-backup-and-restore.md), tool chain B: `pg_dump`, rclone, age).

```sh
# Once: a key pair. Move the private key (identity) OFF this machine; backups need only the public key.
deployments/compose/scripts/backup.sh keygen /media/offline/morrow-glow-backup-identity.txt
# Back up the running Playground to a directory outside the repository.
deployments/compose/scripts/backup.sh create ~/morrow-glow-backups
# Check that an archive restores, in a throwaway project; the running Playground is not touched.
deployments/compose/scripts/restore.sh --verify --identity /media/offline/morrow-glow-backup-identity.txt ~/morrow-glow-backups/ARCHIVE.tar.age
# After a loss: the project must be empty, then restore.
deployments/compose/scripts/reset.sh --yes --secrets
deployments/compose/scripts/restore.sh --identity /media/offline/morrow-glow-backup-identity.txt ~/morrow-glow-backups/ARCHIVE.tar.age
```

| Command | What it does | Verified |
|---|---|---|
| `backup.sh keygen IDENTITY_FILE` | `age-keygen` in a container without network makes a post-quantum hybrid key pair (ML-KEM-768 + X25519, the age 1.4.0 default). The identity goes to `IDENTITY_FILE` (mode `0600`; refused if the file exists or is inside the repository), the public key (recipient) to `secrets/backup-recipient.txt` (`--recipient FILE` to choose) | Test: `0600`, the recipient file holds one public key and no private key, nothing is overwritten, no identity inside the repository |
| `backup.sh create OUT_DIR` | Copies the secrets file, dumps the Polaris database (`pg_dump -Fc` in the PostgreSQL container), then copies every RustFS bucket (rclone 1.76.1 on the project's internal network), in that order (ADR-0010 rule 2), and the text of the saved models, if the demo ran, into a private staging directory under `TMPDIR`. Refuses a secrets file that a restore would refuse (see below). Packs it with a manifest of every file's size and SHA-256 (`backup/archive.py`) and encrypts the tar to the recipient. The archive is written under a temporary name, then renamed to `morrow-glow-PROJECT-UTCTIME.tar.age`, mode `0600`. The staging directory is removed at exit | Test: one archive, `0600`, no staging file left; no secret value and no catalog, Iceberg or Parquet string in the archive (all of them are in the decrypted tar); a commit between the dump and the copy (ordering test) |
| `restore.sh --identity FILE ARCHIVE` | Refuses a project that has containers, volumes, networks or a secrets file (exit 2, nothing changed). Decrypts the whole archive and checks every file against the manifest before anything is created: only regular files, only at the names the manifest lists, each once, with its size and SHA-256; the secrets file may hold only `MG_NAME=VALUE` lines with letters and digits as values, and comments. Then writes the secrets file (`0600`), starts PostgreSQL and RustFS, runs `polaris-db-setup`, restores the catalog dump as the database's owner `polaris`, not a superuser (`pg_restore --no-owner --no-privileges --exit-on-error`, leaving out the schema entry that `polaris-db-setup` created), copies the objects back and checks them (`rclone check --one-way`), and starts Polaris. It then deletes from RustFS the objects that no table of the restored catalog references: the files of tables created after the catalog dump, and metadata files of the same or a later version than a table's current one (the archive keeps them). Otherwise dlt, which registers a table from the last metadata file at its location when the catalog lacks it, would bring such a table back on the next sync and load its rows twice. Then it starts the rest of the stack. Last, `mg_writer` and `mg_reader` must get tokens, and every table must load as `mg_reader` and name a metadata file that was restored | Test: after `reset.sh --yes --secrets`, the restored catalog names, for every table, the metadata file of the catalog dump; the files of the table created during the backup are not put back; the ingestion finds the same rows and snapshots; both principals sign in; a later sync loads the remaining days to the original's row counts |
| `restore.sh --verify ...` | The same restore into a throwaway project (its own name, secrets directory and S3 port), then `down --volumes` (ADR-0010 rule 5) | Test: exit 0, nothing left behind, the original untouched. A wrong identity, one changed byte and a public key given as identity are refused before anything is created. Unit tests: crafted archives (paths, links, duplicates, sizes, hashes, other lines in the secrets file) are refused |

[`tests/backup-restore.sh`](tests/backup-restore.sh) runs these checks against a Playground with Bronze loaded by the dlt ingestion; `.github/workflows/backup-restore.yml` runs it in CI when the Compose files, the generator or the ingestion change. The first run downloads age from GitHub, checks the tarball and both binaries against [`backup/age.sha256`](backup/age.sha256) and builds the local image `morrow-glow-age:1.4.0` from them ([`backup/Dockerfile.age`](backup/Dockerfile.age)); age and rclone run without capabilities, with a read-only root file system, as the invoking user; age has no network.

Host guidance (ADR-0010, threat model TM-C9):

- Use full-disk encryption and keep the OS updated.
- Treat membership of the `docker` group as administrator rights: whoever controls Docker can read the volumes and the secrets.
- Keep the secrets file `0600` (`init-secrets.sh` sets it).
- Keep the identity apart from this machine (a password manager or an offline medium). Whoever holds the identity and an archive can read all the data and the secrets in it.
- Copy archives off this machine, at least one out of its reach (offline, or under a retention lock). An archive on a disk that stays connected can be encrypted by ransomware along with everything else.
- Run `restore.sh --verify` on a backup you rely on.

Limitations of the backup:

- A full copy every time: no incremental backup and no deduplication.
- Plaintext is staged under `TMPDIR`: a backup needs free space for one full copy, a restore for two (the decrypted tar and the unpacked files). Point `TMPDIR` at an encrypted disk.
- Not in the archive: the demo pipeline's run history (Dagster storage, dbt run directories), the landing files and the installed ingestion packages. Definitions live in git (ADR-0010 rule 1); the landing files come from the seeded generator.
- No table maintenance deletes files yet. Once snapshot expiry or compaction exist, they must be paused during a backup (ADR-0010 rule 2).
- Only objects are copied, not bucket settings; `lakehouse-bootstrap` creates the warehouse bucket again.
- The credentials are restored as they were; no command issues new ones.
- Tested on Linux (amd64) with Docker Engine 29.9.3 and Compose 5.7.1; age is pinned for linux-amd64 and linux-arm64 Docker hosts. Not tested with Docker Desktop, where the staging directory must be shared with the Docker VM.
- The commands write a local file. Off-device targets and retention locks are the user's choice; none is tested here.
- Archives are not signed. age keeps them secret, but anyone who has the public key can make an archive that your identity decrypts. Restore only archives you made. The checks above limit what a crafted archive can do to the host and to the secrets file, and the catalog is restored without superuser rights, but a crafted archive's catalog and objects would still become the Playground's data.

## Project domains

The project's own domains and published identifiers live in one file,
[`config/domains.toml`](../../config/domains.toml). The values below are filled
in from it by `python3 tools/domains.py write` and verified by
`python3 tools/domains.py check` (pre-commit and CI); do not edit them by hand.
They are placeholders until the founder fixes the project name (D001) and the
repository owner (D011). Design: [ADR-0009](../../docs/adr/0009-domain-configuration.md).

- Local stack (this Compose project), loopback only:
  <!-- domains:begin env=dev key=site_domain fmt="`{}`" -->
  `localhost`
  <!-- domains:end -->
- Production site:
  <!-- domains:begin env=prod key=site_domain fmt="`{}`" -->
  `morrow-glow.example`
  <!-- domains:end -->
- Ontology IRI base (the same in every environment):
  <!-- domains:begin key=iri_base fmt="`{}`" -->
  `https://morrow-glow.example`
  <!-- domains:end -->

## Resources

Measured on 2026-12-10 (linux/amd64, Docker Engine 29.9.3), 20 s after both services were healthy, with an empty store; Polaris on 2026-12-11 after start-up with one catalog. These numbers are input to the ADR-0004 stage 2 sizing; data and Dagster (W7) will add to them.

| | PostgreSQL | RustFS | Polaris |
|---|---|---|---|
| Memory (`docker stats`) | about 37 MiB (28 MiB on 2026-12-11) | about 25 MiB (about 60 MiB after a 24 MiB upload in the W2 spike) | about 290 MiB; limit 1 GiB (`mem_limit`), from which the JVM sizes its heap |
| CPU at idle | below 0.1 % | below 0.1 % | not measured yet |
| Volume after first start | about 41 MB | about 7 kB | none (state in PostgreSQL) |
| Image size on disk | 449 MB | 502 MB | 1.17 GB; admin tool 852 MB |
| Host ports | none | `127.0.0.1:9000` with `compose.dev.yaml` only (S3; `MG_RUSTFS_S3_PORT`) | none |

From `up -d --wait` to all services healthy and the Polaris jobs completed: about 3 s without Polaris, about 8–9 s with it, images present. `lakehouse-bootstrap` then takes about 3 s on the first start and about 1 s on later starts.

Keep `secrets/compose.env` private: it is plain text on disk (directory `0700`, file `0600`) and git-ignored. Do not paste it, or `docker compose` debug output, into issues.

## Security properties

| Property | How | Verified |
|---|---|---|
| Images pinned | Multi-arch index digests (PostgreSQL 18.7 Alpine, RustFS 1.0.7, Apache Polaris 1.9.1 server and admin tool) | Smoke test |
| Nothing listens beyond loopback | Only RustFS's S3 port is published, on the literal `127.0.0.1`; PostgreSQL and Polaris publish nothing | Smoke test; also fails on a deliberately mutated `compose.yaml` (Polaris port published, 2026-12-11) |
| No default credentials | Random credentials from `init-secrets.sh`, which stops without writing anything if no random value can be generated; RustFS rejects its well-known default and a wrong secret; PostgreSQL rejects a wrong or missing password over TCP, on loopback and on its network address; Polaris's root principal is bootstrapped with the generated secret (at its defaults Polaris generates one and prints it), and a wrong secret is rejected | Smoke test; the PostgreSQL checks also fail on deliberately mutated scripts and `compose.yaml`; the Polaris checks fail when the server is left in memory (2026-12-11) |
| Fail closed on missing secrets | No secrets file: `compose.sh` refuses. Unset variable: Compose refuses to start. Empty value: no secret file is mounted and RustFS refuses to start (`*_FILE` unreadable). Without the `*_FILE` variables RustFS would silently use its default credential (ADR-0002) | Smoke test |
| Secrets stay out of metadata and logs | Passed as Compose secrets, read through `*_FILE` or, for Polaris, by `polaris/run.sh`; inside the container each file is `0400` and owned by the service user; no value appears in `docker inspect`, `docker compose config` or any container's log, and Polaris prints no generated root credentials | Smoke test; also fails when the Polaris database password is set as a plain environment variable (2026-12-11) |
| No update check | `RUSTFS_CHECK_UPDATE=false`: by default RustFS 1.0.7 looks up `version.rustfs.com` at start-up; with the switch off, no DNS query or connection was seen in 120 s idle plus S3 operations (packet capture, 2026-12-10) | Smoke test checks the setting; the capture is manual (telemetry inventory) |
| Admin console off | `RUSTFS_CONSOLE_ENABLE=false` (the image enables the console by default) | Smoke test: port 9001 does not answer |
| No cloud metadata lookups from Polaris | `OTEL_JAVA_DISABLED_RESOURCE_PROVIDERS` names the OpenTelemetry GCP resource detector, which looks up `metadata.google.internal` at start-up even though the OpenTelemetry SDK is off; only S3 storage is enabled (`["S3"]`), because the GCS and Azure credential chains look for a metadata server; `AWS_EC2_METADATA_DISABLED=true`. With these settings no DNS query or connection was seen in 90 s (packet capture, 2026-12-11) | Smoke test checks the detector setting and that a GCS catalog is refused; also fails when the setting is removed (2026-12-11); the capture is manual (telemetry inventory) |
| Polaris catalog persisted | `relational-jdbc` in database `polaris`, schema `polaris_schema` (the image default is in memory, lost on restart) | Smoke test: tables in the schema; a catalog survives a restart |
| No credential vending | Catalog `playground` has `stsUnavailable: true`; a table load returns only the S3 endpoint, region and path-style setting, no storage credentials; a load that asks for vended credentials (`X-Iceberg-Access-Delegation: vended-credentials`) is refused with 400; `lakehouse-bootstrap` stops if vending is switched on | Smoke test |
| Least-privilege catalog principals | Clients use `mg_writer` or `mg_reader`, not `root`. Measured boundary: `mg_writer` creates a table (a second create of the same name gets 409) and commits a metadata change, but cannot drop a table (403); `mg_reader` lists and loads tables, but cannot create a namespace or table, commit or drop (403). A wrong client secret gets 401. `lakehouse-bootstrap` stops on an extra grant (drift) | Smoke test, including the drift case: an extra `TABLE_DROP` grant stops the job with exit 1, and it completes again once the grant is revoked |
| No leftover anonymous volumes | The PostgreSQL and RustFS images declare a volume; the two jobs that use these images mount a 64 KiB tmpfs there, so Docker creates no anonymous volume that `down` would leave behind | Smoke test: every container mounts only the project's named volumes |
| PostgreSQL, Polaris and the jobs isolated | Only on the `internal` network (`internal: true`: no outbound access, no published ports) | Smoke test |
| Reduced privileges | Every container drops all capabilities and sets `no-new-privileges`; PostgreSQL and `polaris-db-setup` run as uid 70, RustFS as uid 10001, Polaris and its admin tool as uid 10000. The `polaris` database role has no superuser, role, database or replication rights | Services start and pass health checks; smoke test checks the role |

## Known limitations

- **RustFS has outbound network access.** A port can be published only from a non-internal network, so RustFS also joins the `published` network, which can reach the outside. With the update check off, no outbound traffic was observed (see "No update check"); the telemetry inventory (W2) records the measurement.
- **The PostgreSQL password is set when its volume is first created.** Generating new secrets later breaks the login until `reset.sh --yes` (which deletes all data); `reset.sh --yes --secrets` does both in the right order. No rotation command exists yet.
- **A reset cannot be undone** except from a backup ("Backup and restore"); the dry run shows what would be deleted.
- **Polaris uses RustFS's own credentials.** It needs S3 credentials to write table metadata; it gets the RustFS root access key, so it can read and write every bucket. So does `lakehouse-bootstrap`, which creates the bucket. A RustFS user limited to the warehouse bucket is planned (threat model TM-E6). Credential vending is off per catalog (`stsUnavailable`), and a catalog on GCS or Azure is refused.
- **A create that asks for vended credentials still creates the table.** Polaris 1.9.1 answers 400 ("Credential vending was requested … but no credentials are available") to a create with `X-Iceberg-Access-Delegation: vended-credentials`, but the table and its first metadata file exist afterwards. No credentials are handed out; clients must send no delegation header (or an empty one). A load with the header is refused without side effects.
- **No schema migration.** `lakehouse-bootstrap` creates missing tables and never changes existing ones; a changed table file takes effect only after a reset.
- **No client on the host can reach Polaris yet.** Clients run on the internal network for now; publishing the catalog port on loopback would put Polaris on a network with outbound access, like RustFS. The W3 writer and the W4 DuckDB integration decide.
- **The Polaris root secret is fixed at the first start.** The bootstrap job skips an existing realm, so a new `MG_POLARIS_ROOT_SECRET` has no effect until `reset.sh --yes` (which deletes all data). `MG_POLARIS_DB_PASSWORD`, in contrast, is set on every start. No rotation command exists yet.
- **Polaris signs tokens with a key pair generated at each start**, so tokens do not survive a Polaris restart; clients request a new one. Polaris also reports, at start-up, that requests without a realm header go to the default realm and that `GET /v1/config` is not authorization-gated. Checked with the catalog bootstrap (2026-12-11): without a token it answers 401; any principal, `mg_reader` included, gets the catalog's base location and the list of endpoints, no credentials. Acceptable for one local realm reachable only from the internal network.
- **No read-only root file system.** Compose copies secrets that come from environment variables into the container, which it refuses for a `read_only` service (Compose v5.7.1).
- **Single superuser for the setup job.** `polaris-db-setup` uses the PostgreSQL superuser password to create the Polaris role; Polaris itself connects with its own role. Dagster's role comes with Dagster (W7).
- **Resource limits only for Polaris.** The JVM would otherwise size its heap from the host's memory. Idle measurements are under "Resources"; limits for the other services come once the full Playground has been measured.
- `init-secrets.sh` and `compose.sh` are interim; the CLI's `init` and `up` (planned) will replace them. Names (`morrow-glow`, `MG_*`, the label `morrow-glow.role`) are provisional under D001.
- Secrets live in an environment file because Compose applies the owner and mode settings for secrets only to secrets that come from environment variables; secrets read from files are bind-mounted with host ownership and are unreadable for non-root services (checked with Compose v5.7.1).
