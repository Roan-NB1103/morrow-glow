# 2026-12-11 — DuckDB query sandbox spike (M1 / W4)

- **PR:** [#22](https://github.com/Roan-NB1103/morrow-glow/pull/22) (draft), branch `claude/m1-duckdb-sandbox`, to `main`. It uses the catalog, principals and table of the lakehouse bootstrap (#19) and the DuckDB pins of the W3 writer spike (#17), both on `main`.
- **Milestone:** M1, roadmap W4 deliverable "DuckDB query integration with sandbox settings (external access off, config locked, pre-fetched extensions)". M1 is approved (`docs/status.md` on `main`).
- **Scope:** a spike that answers ADR-0006 validation plan item 4. It does not decide D003 or how the product runs DuckDB.

## Acceptance test

1. With the sandbox settings, a DuckDB 2.0.1 session queries `demo.events` through Polaris as `mg_reader` and gets the seeded rows.
2. In that session, a query cannot:
   - read `/etc/passwd` or fetch a URL (roadmap W4 exit criterion);
   - write local files, attach databases or reach the management API;
   - install or load extensions, change the configuration, or reveal secret values.
3. The checks tell a sandbox refusal apart from a network error. A control run without the settings must fail.
4. Known gaps are reported as checks marked TODO, not hidden.

## What changed

| File | Change |
|---|---|
| `spikes/w4-duckdb-sandbox/` | `run.sh` (harness), `sandbox.py` (seed and checks), `compose.sandbox.yaml` (two clients on the internal network), `requirements.in`/`.txt` (DuckDB 2.0.1 with hashes), `duckdb-extensions.sha256`, `README.md` (results and findings) |
| `docs/security/threat-model.md` | TM-D1 status: measured, with what is open |
| `docs/adr/0006-iceberg-writer.md` | Validation plan item 4: result and what is still missing |
| `docs/dependencies/inventory.toml` | The spike's Python image added to the existing entry (same digest as the W3 spike); DuckDB note |
| `spikes/w3-iceberg-writer/README.md` | "Not tested: DuckDB with the W4 sandbox settings" now links here |

## Evidence

`spikes/w4-duckdb-sandbox/run.sh` on 2026-12-11 (Docker Engine 29.9.3, Compose 5.7.1, linux/amd64):

- 36 ok;
- 2 `not ok … # TODO read-only storage identity (TM-E6)`;
- "all checks passed", exit 0, 24 s.

Afterwards no container, volume or network of the project is left. The full check list is in the spike's README.

Control (mutant): without `enable_external_access = false` and `lock_configuration = true`, 15 checks fail and the run exits 1. URL fetches then fail with network errors instead of the sandbox's refusal; the checks tell the two apart.

`pre-commit run --all-files`, `shellcheck` and `tools/license_watch.py` (0 failures) pass.

## Findings

These are in the spike's README, with details:

1. With external access off, DuckDB cannot reach the Iceberg catalog: tables load lazily through its file system layer. The catalog's REST prefix must be in `allowed_directories`. The management API stays refused.
2. `allowed_directories` allows writes as well as reads. With the RustFS root key, the only storage identity the Playground has, a statement in the session can write objects under the catalog's prefix. A refused `INSERT` leaves a manifest and a manifest list behind. A read-only storage identity for the query path is needed before any API or MCP route reaches DuckDB (TM-E6, planned W10).
3. Network isolation is the backstop. The sandbox settings are not meant to make arbitrary SQL safe; only platform-generated read-only queries should reach a session (TM-D1).
4. `duckdb_secrets()` shows S3 key IDs (here the generated RustFS access key); secret keys, client secrets and tokens are redacted.
5. `current_setting('disabled_filesystems')` reads empty after it is set in 2.0.1, although the file system is off.
6. Compose 5.7.1 refuses `read_only: true` for a service that gets secrets from environment variables.

## Limitations and follow-ups

- **Read-only storage identity:** RustFS user and policy management is not verified yet. It is the next step for the query path.
- Time and row limits, cancellation and the product's DuckDB process are W10 (API).
- linux/amd64 only.

## Waiting on the founder

- Review this PR.
- Decide whether the read-only storage identity for the query path (part of TM-E6) moves forward from W10 to M1/M2.
