# Spike: dbt version check (W6)

Status: **throwaway experiment, M2 / week 6.** First item of week 6 in `ROADMAP_16_WEEKS.md`: "dbt version check: dbt OSS v2 first, dbt Core 1.x with dbt-duckdb as fallback (founder decision 2026-12-11; Polaris write, offline driver, telemetry off, arm64)". The decision it informs is [ADR-0013](../../docs/adr/0013-dbt-v2-with-duckdb-driver.md) (Proposed).

## Acceptance test

The spike passes when, on the Playground stack (Polaris on RustFS) and without the founder's decision on anything new:

1. dbt-oss (the Apache-2.0 distribution of dbt v2) builds Iceberg models through Polaris as the least-privilege writer `mg_writer`, and `mg_reader` reads the result back.
2. Nothing is downloaded at run time: no driver from the dbt Labs CDN, no DuckDB extension.
3. dbt's telemetry is off, measured by recording the dbt container's DNS lookups and connection attempts, with a positive control.
4. The same works on linux/arm64.
5. No secret value appears in dbt's output, logs or `target/` files, or in the stack's logs.

Result on 2026-12-12: all five items pass on linux/amd64 (`run.sh`, 17 checks), and the same 17 checks pass with the dbt client on linux/arm64 under QEMU emulation (see "arm64" below; arm64 hardware not tested). The fallback (dbt Core 1.x with dbt-duckdb) was not needed and was not tested.

## What was found

| Question | Answer (measured unless marked) |
|---|---|
| Distribution | `dbt-oss` 2.0.15 (2026-12-03), Apache-2.0 (PyPI `license_expression`). PyPI has only an sdist whose build backend downloads a prebuilt wheel from the GitHub release `dbt-labs/dbt` v2.0.15 and checks it against SHA-256 values in the sdist; `requirements.txt` takes the same wheels from the release directly, with the same hashes. The wheel's CycloneDX SBOM lists 807 Rust components, all under permissive or OSI licenses (details in ADR-0013). The default `pip install dbt` gives the proprietary distribution instead; it is not used. |
| DuckDB driver | dbt v2 does not ship database drivers. For DuckDB it looks for a driver by name through the ADBC driver manager, then downloads one from `https://public.cdn.getdbt.com`. That host is not reachable from the Playground, and per the dbt documentation the CDN's DuckDB driver cannot load extensions, which Iceberg needs. The spike points dbt at **DuckDB's own shared library** (`libduckdb.so` 2.0.1 from the DuckDB GitHub release, checksum in `libduckdb.sha256`; its ADBC entry point is `duckdb_adbc_init`) with an ADBC driver manifest in `/etc/adbc/drivers/duckdb.toml` (`adbc/duckdb.toml`). Without the manifest and without a network, `dbt debug` reports "Failed to load `duckdb` driver from name, then failed to load it from the CDN". |
| Extensions | dbt runs `INSTALL`/`LOAD` for the profile's `extensions` before it applies `settings`, so `extension_directory` in `settings` comes too late. The checked extension files are mounted read-only at DuckDB's default directory (`$HOME/.duckdb/extensions`); `INSTALL` finds them there and downloads nothing. Auto-install and auto-load are off. |
| Polaris write | `catalogs.yml` (`type: iceberg_rest`, `access_delegation_mode: NONE`, OAuth2 secret from the profile) and `flags: use_catalogs_v2: true`. dbt generates the `ATTACH`. Built: one `table` model and two `incremental` models (`append`, and `merge` on a unique key), 6 `unique`/`not_null` tests, as `mg_writer`; a second build adds batch 2. `mg_reader` reads 4 events, the merged customers and the table's 3 rows; its own attempt to write is refused by Polaris (403). |
| Rebuilding a `table` model | **Refused.** dbt replaces the table by dropping it, and the writer role has no drop privilege (`DROP_TABLE_WITHOUT_PURGE`, 403). The old table stays intact. `incremental` models do not drop and work. Granting the writer `TABLE_DROP` is a security change for the founder (ADR-0013, decision 2). |
| Telemetry | On by default: `p.vx.dbt.com` is looked up on every run. `DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false` alone switches it off. **`DO_NOT_TRACK=1` alone does not**, although dbt's documentation says it does. Both are set in `compose.dbt.yaml`. With them, the writer's runs look up only `polaris` and `rustfs`, and nothing tries to connect outside the stack network. |
| Secrets | `entry.sh` writes `profiles.yml` from `project/profiles.yml.in` at start-up into a directory only the container user can read; Python reads the Compose secret files itself, so no secret passes through an environment variable or an argument list (ADR-0006). None appears in dbt's output, `logs/`, `target/` or the stack's logs. dbt creates its files world-writable under the container's umask, so `entry.sh` sets `umask 077`. |
| Schema names | dbt's default naming gives `main_spike_dbt`; the project overrides `generate_schema_name` so the Iceberg namespace is the configured schema (`spike_dbt`), as the dbt documentation suggests. |
| Settings order | dbt applies `settings` after it creates the secrets, so `allow_persistent_secrets = false` fails ("Changing Secret Manager settings after the secret manager is used is not allowed") and is left out. The secrets dbt creates are temporary (in memory). The DuckDB sandbox settings of the W4 spike (`enable_external_access`, `lock_configuration`) were not tried: this is a pipeline path, not reachable from the API or MCP. |

## arm64

The release has a manylinux_2_28 aarch64 wheel (hash in `requirements.txt`), DuckDB publishes `duckdb-shared-libs-linux-arm64.tar.gz` (checksum in `libduckdb.sha256`) and linux_arm64 extensions (checksums in `duckdb-extensions.sha256`). `run.sh` runs the dbt client on arm64 when given `SPIKE_PLATFORM=linux/arm64` and an arm64 image (see the header of `run.sh`).

Result on 2026-12-12: 17 of 17 checks passed, the same as on amd64 (finding F6 included). Details and output in the [progress file](../../docs/progress/2026-12-12-dbt-version-check.md). Limits of that run:

- The dbt client ran under QEMU user-mode emulation on an amd64 host; Polaris and RustFS stayed on amd64.
- Docker Hub refused the arm64 pull of `python:3.13-slim` (rate limit), so the client image was an Ubuntu 24.04 arm64 root file system built with `debootstrap` (CPython 3.12.3), not the pinned image.
- Not tested on arm64 hardware.

## Run

```sh
spikes/w6-dbt-version/run.sh
```

Needs Docker with Compose, `uv`, `curl` and `sha256sum`; with root, `tcpdump` and `nsenter` it also records the dbt container's traffic and measures the telemetry switches (otherwise those checks are skipped and said so). It downloads about 120 MB (the dbt-oss wheel and the DuckDB library from GitHub, the extensions from `extensions.duckdb.org`), starts its own Compose project and removes it afterwards. Last runs: 2026-12-12, Docker Engine 29.9.3, Compose v5.7.1: linux/amd64, 17 checks, all passed; dbt client on linux/arm64 under QEMU, 17 checks, all passed.

## Files

| File | Purpose |
|---|---|
| `run.sh` | The checks above |
| `compose.dbt.yaml` | `dbt-writer` and `dbt-reader` clients on the stack's internal network; each receives only its own catalog secret |
| `requirements.in`, `requirements.txt` | dbt-oss wheels from the GitHub release and their dependencies, with hashes (`uv pip compile --universal --generate-hashes`) |
| `libduckdb.sha256`, `duckdb-extensions.sha256` | Checksums of the DuckDB 2.0.1 shared library archives and extensions (amd64 values as in the W3/W4 spikes) |
| `adbc/duckdb.toml` | ADBC driver manifest that points dbt at DuckDB's library |
| `project/` | The throwaway dbt project: `dbt_project.yml`, `catalogs.yml`, `profiles.yml.in`, three models with tests, the schema-name macro and `entry.sh` |

## Limitations

- Synthetic rows only; the real Silver and Gold models are the next week-6 items.
- dbt v2 ships its own build of DuckDB through the CDN (not examined: the CDN is unreachable here); the spike uses DuckDB 2.0.1 instead, the version of the W3/W4 spikes. That combination is checked only by these 17 checks.
- The clients use RustFS's root key for data files, as in the W3/W4 spikes (threat TM-E6). A refused commit (the reader's, or the table rebuild) can leave unreferenced data files behind.
- Upgrades of dbt-oss can change all of the above, including the telemetry switches: re-run this spike on every upgrade.
