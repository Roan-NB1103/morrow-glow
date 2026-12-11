# 2026-12-11 — Polaris catalog service in the Playground (M1 / W3)

- **PR:** [#16](https://github.com/Roan-NB1103/morrow-glow/pull/16) (draft), branch `claude/m1-polaris-service`. **Stacked on [#15](https://github.com/Roan-NB1103/morrow-glow/pull/15)** (`claude/m0-main-review`): both change `init-secrets.sh` and `smoke-test.sh`. Merge #15 first; this PR's base then moves to `main`.
- **Milestone:** M1, roadmap W3 deliverable "Polaris Compose service on RustFS (credential vending off or scoped)". M1 was approved by the founder in the agent session on 2026-12-11; the formal record is in #14.

## Acceptance test

`deployments/compose/scripts/smoke-test.sh` on a fresh project:

1. The stack starts with generated secrets: PostgreSQL, RustFS and Polaris healthy, the two one-shot jobs exited with code 0.
2. Polaris has no published port and is attached only to the internal network (no outbound access); so are the jobs.
3. Polaris persists its catalog in PostgreSQL (`relational-jdbc`, schema `polaris_schema`), with a role that has no superuser, role or database rights. A catalog survives `down` and `up`; the bootstrap job skips the existing realm.
4. Root principal: the generated secret gets a token, a wrong one gets 401; Polaris prints no generated root credentials; no secret value appears in `docker inspect`, `docker compose config` or any container's log.
5. Only S3 storage: a GCS catalog is refused (400); a catalog on RustFS with `stsUnavailable` (no credential vending) is created (201).
6. The GCP metadata lookup is switched off by configuration.
7. Health checks, `health.sh` (jobs shown as `completed`) and `reset.sh` cover Polaris; after a reset Polaris is bootstrapped again with the kept secret and has no catalogs.

Result: **62/62 checks pass** (about 90 s, Linux amd64, Docker Engine 29.9.3, Compose v5.7.1).

## What changed

| File | Change |
|---|---|
| `deployments/compose/compose.yaml` | Services `polaris-db-setup` (job, PostgreSQL image), `polaris-bootstrap` (job, Polaris admin tool 1.9.1, new pinned image) and `polaris` (server 1.9.1, the digest pinned in the W2 spike); secrets `polaris_db_password`, `polaris_root_secret`; label `morrow-glow.role=job` for jobs; `mem_limit: 1g` for the two JVM containers |
| `deployments/compose/polaris/db-setup.sh` | Idempotent role, database and schema setup; the password reaches `psql` through `\set` with a backtick command and statement logging is off for the session |
| `deployments/compose/polaris/run.sh` | Entrypoint wrapper: reads the secret files and exports them for the Java process only; the admin tool reads the bootstrap credentials from a pipe |
| `deployments/compose/scripts/init-secrets.sh` | Adds missing values to an existing secrets file and keeps existing ones, so an existing Playground keeps its credentials and data |
| `deployments/compose/scripts/health.sh` | One-shot jobs are healthy when exited with code 0 (`completed`) |
| `deployments/compose/scripts/smoke-test.sh` | 42 → 62 checks |
| `apps/cli/src/doctor.rs`, `apps/cli/tests/doctor_docker.rs` | Jobs; generic plain-credential check; Polaris checks `persistence`, `telemetry`, `storage-types`; 8 unit tests and 2 end-to-end tests added |
| `deployments/compose/README.md`, `apps/cli/README.md`, `README.md` | Usage, security properties, limitations, resources |

## Findings

| # | Finding | Evidence | Handling |
|---|---|---|---|
| 1 | **Source of the `metadata.google.internal` lookup** (telemetry inventory F2): the OpenTelemetry SDK autoconfiguration runs resource providers even though `quarkus.otel.sdk.disabled=true`; `io.opentelemetry.contrib.gcp.resource.GCPResourceProvider` (opentelemetry-gcp-resources 1.37.0-alpha, with `GCPPlatformDetector` from detector-resources-support 0.33.0) queries the metadata server | Thread dumps (`SIGQUIT`) of Polaris with DNS queries held unanswered show `GCPPlatformDetector.isRunningOnGcp` → `GCPMetadataConfig.fetchAttribute` under `AutoConfiguredOpenTelemetrySdkBuilder.build`. `NO_GCE_CHECK=true`, `GOOGLE_CLOUD_PROJECT` and S3-only storage did not stop the lookup | `OTEL_JAVA_DISABLED_RESOURCE_PROVIDERS=io.opentelemetry.contrib.gcp.resource.GCPResourceProvider` (the OpenTelemetry autoconfigure switch). With it: no DNS query or connection in 60 s (also as a system property and with the `QUARKUS_` prefix). Shipped settings: see "Egress measurement" |
| 2 | Polaris prints generated root credentials at its defaults (F3) | W2 spike | Bootstrap with the generated secret by the admin tool; smoke test checks every container log for all secret values and the phrase Polaris uses |
| 3 | Polaris keeps its catalog in memory at its defaults (F4) | Image `application.properties` | `relational-jdbc` in PostgreSQL; smoke test and `doctor` check it |
| 4 | Compose refuses `read_only: true` for a service with secrets that come from environment variables ("cannot create secret … in read-only service") | Compose v5.7.1 | No read-only root file system; recorded as a limitation |
| 5 | Polaris's production readiness check also warns about realm-header defaulting, ungated `GET /v1/config` and a token-signing key pair generated at start | Polaris start-up log | Accepted for one loopback realm; recorded as limitations; revisit with the catalog bootstrap (W3) |
| 6 | The JVM sizes its heap from the host's memory without a container limit; the persistence cache reported about 6.8 GB capacity on a 16 GB host | Polaris start-up log | `mem_limit: 1g` for the two JVM containers (about 290 MiB in use after start-up) |
| 7 | gitleaks flagged a fixture value in the first version of the new smoke-test check | pre-commit | Replaced with an obviously fake low-entropy value; the hook was not bypassed |

## Mutants (each must fail, and only where expected)

| Mutant of `compose.yaml` | Failing checks |
|---|---|
| Polaris server without `POLARIS_PERSISTENCE_TYPE` (in memory) | 7: generated root credentials printed, persistence setting, token, GCS refusal, catalog creation, catalog after restart, bootstrap after reset |
| Polaris port published on `127.0.0.1` with the non-internal network | 2: no published port, internal network only |
| GCP detector switch removed | 1: GCP metadata lookup |
| `QUARKUS_DATASOURCE_PASSWORD` as a plain variable | 1: secret value leak |

## Egress measurement

`tools/observe-egress.sh` from #9 (not on `main` yet), Polaris 1.9.1 alone (in memory, no database), 90 s:

- With the Playground's settings (`OTEL_JAVA_DISABLED_RESOURCE_PROVIDERS`, S3 only, `AWS_EC2_METADATA_DISABLED=true`, no file log): **no DNS query and no connection attempt** (exit 0).
- At defaults, same run for comparison: `metadata.google.internal.` queried, no connection attempt (exit 1), as recorded in W2.

The telemetry inventory (#9) records the source and the switch of F2 and links here.

## Checks

- `smoke-test.sh`: 62/62; 4 mutants fail as listed; no containers, volumes or networks left.
- `cargo fmt`, `cargo clippy --all-targets -D warnings`: clean. `cargo test`: 32 + 6 passed; `-- --ignored`: 7 end-to-end passed.
- `morrow-glow doctor` on a running Playground: 29 ok, 0 warnings.
- ShellCheck 0.11.0 clean on the changed scripts; pre-commit passed.

## Waiting on the founder

- Review and merge #15, then this PR.
- Decide how host clients reach Polaris (loopback port on a network with egress, like RustFS, or clients only inside the internal network); needed by the W3 writer and W4 DuckDB.
- Dependency inventory (#8): add the admin-tool image (same project, Apache-2.0 label, UBI base) and set Polaris to pinned once #8 and this PR are merged.
- Proposed only, no change needed now: a RustFS user limited to the warehouse bucket for Polaris (TM-E6).
