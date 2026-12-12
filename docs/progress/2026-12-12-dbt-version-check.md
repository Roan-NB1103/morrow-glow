# W6: dbt version check (dbt-oss v2 with DuckDB's own driver)

- Date: 2026-12-12
- PR: [#39](https://github.com/Roan-NB1103/morrow-glow/pull/39) (draft), branch `claude/m2-dbt-version-check`, independent of other open PRs
- Milestone: M2 (approved), roadmap W6, first deliverable
- Decision record: [ADR-0013](../adr/0013-dbt-v2-with-duckdb-driver.md) (Proposed)

## Acceptance test

From the roadmap item "dbt OSS v2 first, dbt Core 1.x with dbt-duckdb as fallback (Polaris write, offline driver, telemetry off, arm64)":

1. dbt-oss builds Iceberg models through Polaris as `mg_writer`, and `mg_reader` reads them back.
2. Nothing is downloaded at run time (no dbt driver from the CDN, no DuckDB extension).
3. Telemetry is off, measured with a positive control.
4. The same works on linux/arm64.
5. No secret value in dbt's output, logs or files, or in the stack's logs.

## Result

- linux/amd64: `spikes/w6-dbt-version/run.sh`, 17 checks, all passed (2026-12-12). Items 1, 2, 3 and 5 hold.
- linux/arm64: the same 17 checks, all passed, with the dbt client under QEMU emulation (2026-12-12; see "arm64" below). Item 4 holds for emulation; arm64 hardware is not tested.
- The fallback (dbt Core 1.x with dbt-duckdb) was not needed and was not tested.

## Findings

1. **Offline driver.** dbt v2 downloads its DuckDB driver from `public.cdn.getdbt.com`, which the Playground cannot reach, and that driver cannot load extensions. DuckDB's own `libduckdb.so` 2.0.1 (GitHub release, checksummed) works as dbt's driver through an ADBC driver manifest in `/etc/adbc/drivers/`. Without the manifest, `dbt debug` reports that it tried the CDN.
2. **Extensions.** dbt installs and loads the profile's extensions before it applies `settings`, so the checked extension files are mounted at DuckDB's default directory, read-only.
3. **Rebuilding a `table` model is refused**: dbt drops the old table, and `mg_writer` has no drop privilege (Polaris 403). The old table stays. `incremental` models (append, merge) work. Founder decision 2 in ADR-0013.
4. **Telemetry.** `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` switches it off. `DO_NOT_TRACK=1` alone does not, contrary to the documentation (telemetry inventory, finding F6). With the switch set, the writer's runs look up only `polaris` and `rustfs`.
5. **Secrets** reach dbt through a profile written at start-up from the Compose secret files, readable only by the container user, never through environment variables or argument lists (ADR-0006). None leaks into output, logs or `target/`.
6. dbt creates its files world-writable; the client sets `umask 077`.

## Evidence

```text
ok - dbt-oss installed from hashes (215M)
ok - DuckDB 2.0.1 shared library matches the recorded SHA-256 checksum
ok - DuckDB extensions match the recorded SHA-256 checksums
ok - without the manifest, dbt finds no DuckDB driver and tries the dbt Labs CDN (refused offline)
ok - Playground stack starts and the lakehouse bootstrap completes (14 s)
ok - dbt debug connects: DuckDB driver from the manifest, extensions loaded, catalog attached
ok - first build as mg_writer: 3 Iceberg models and 6 tests succeed
ok - second build: incremental append and merge models and their tests succeed
ok - rebuilding the table model is refused: mg_writer may not drop tables (known limitation)
ok - mg_reader reads the results: 4 appended events, merged customers, the table's 3 rows kept
ok - mg_reader cannot write: Polaris refuses its commit (403)
# DNS names looked up by the writer's runs: polaris rustfs
ok - with telemetry off, dbt looks up only polaris and rustfs: no dbt Labs host, no CDN
ok - no connection attempt leaves the stack network
ok - positive control: with both switches unset, dbt looks up its telemetry host p.vx.dbt.com
ok - DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false alone switches telemetry off
# finding: with DO_NOT_TRACK=1 alone, dbt-oss 2.0.15 still looks up p.vx.dbt.com
ok - no secret value in dbt's output, logs, target/ files or the stack's logs
# all checks passed
```

Also: `tools/license_watch.py` (offline) 0 failures, 0 warnings; link check 0 problems; shellcheck clean; pre-commit hooks pass.

## arm64

How it ran (2026-12-12):

- The dbt client ran on linux/arm64 under QEMU user-mode emulation (`qemu-user-static` 8.2.2 from Ubuntu, registered through binfmt_misc) on the amd64 host. Polaris and RustFS ran natively on amd64.
- Client image: Docker Hub refused the arm64 pull of the pinned `python:3.13-slim` (HTTP 429, rate limit). An Ubuntu 24.04 (noble) arm64 root file system was built with `debootstrap` from `ports.ubuntu.com` and imported as the local image `mg-spike-arm64-noble:local` (CPython 3.12.3).
- Packages: the aarch64 wheels of `requirements.txt` installed for Python 3.12 with `--require-hashes`; the DuckDB library and extensions for linux_arm64 matched their recorded checksums.

```sh
SPIKE_PLATFORM=linux/arm64 SPIKE_IMAGE=mg-spike-arm64-noble:local SPIKE_PYTHON_VERSION=3.12 \
  SPIKE_S3_PORT=19710 spikes/w6-dbt-version/run.sh
```

```text
# dbt version check, project mg-dbt-32374, dbt client on linux/arm64
ok - dbt-oss installed from hashes (186M)
ok - DuckDB 2.0.1 shared library matches the recorded SHA-256 checksum
ok - DuckDB extensions match the recorded SHA-256 checksums
ok - without the manifest, dbt finds no DuckDB driver and tries the dbt Labs CDN (refused offline)
ok - Playground stack starts and the lakehouse bootstrap completes (13 s)
ok - dbt debug connects: DuckDB driver from the manifest, extensions loaded, catalog attached
ok - first build as mg_writer: 3 Iceberg models and 6 tests succeed
ok - second build: incremental append and merge models and their tests succeed
ok - rebuilding the table model is refused: mg_writer may not drop tables (known limitation)
ok - mg_reader reads the results: 4 appended events, merged customers, the table's 3 rows kept
ok - mg_reader cannot write: Polaris refuses its commit (403)
# DNS names looked up by the writer's runs: polaris rustfs
ok - with telemetry off, dbt looks up only polaris and rustfs: no dbt Labs host, no CDN
ok - no connection attempt leaves the stack network
ok - positive control: with both switches unset, dbt looks up its telemetry host p.vx.dbt.com
ok - DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false alone switches telemetry off
# finding: with DO_NOT_TRACK=1 alone, dbt-oss 2.0.15 still looks up p.vx.dbt.com
ok - no secret value in dbt's output, logs, target/ files or the stack's logs
# sizes: dbt-oss with packages 186 MB; DuckDB library 96 MB; extensions 81 MB
# all checks passed
```

What this does not show:

- arm64 hardware: emulation runs the same binaries, but not on a real arm64 CPU or kernel.
- The pinned client image on arm64: the run used Ubuntu's Python 3.12, not `python:3.13-slim`.
- Polaris and RustFS on arm64: they stayed on amd64.

## Waiting on the founder

- ADR-0013 decision 1 (technical): dbt-oss 2.0.15 with DuckDB's own library as dbt's driver.
- ADR-0013 decision 2 (security): how tables get rebuilt. Recommended: keep `mg_writer` without the drop privilege and use incremental models for now.
- Whether to report finding F6 (`DO_NOT_TRACK=1` ignored) upstream: that is public communication.

## Next

The remaining week-6 items: Silver models, Gold facts and dimensions, tests and docs, the SCD2 fixture, the metric golden query, vendored dbt packages, and the preview stage 1 workflow (staged under `.github/workflows-pending/`).
