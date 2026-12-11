# 2026-12-11 — Iceberg writer choice: ADR-0006 and writer spike (M1 / W3)

- **PR:** [#17](https://github.com/Roan-NB1103/morrow-glow/pull/17) (draft), branch `claude/m1-iceberg-writer-adr`. The branch started on #16; #16 is now on `main`, so the PR is against `main` and independent.
- **Milestone:** M1 (approved, recorded on `main` by #14), roadmap W3 deliverable "Iceberg writer choice/ADR"; decision log D003.

## Acceptance test

`spikes/w3-iceberg-writer/run.sh` on a fresh throwaway project of the Playground stack, with the client on the internal network:

1. Client dependencies are verified before use:
   - Python packages from hashes;
   - DuckDB extensions against recorded SHA-256 sums;
   - a tampered extension is refused by DuckDB's signature check.
2. PyIceberg 0.12.0 and DuckDB 2.0.1 each:
   - create a namespace and a table through Polaris;
   - append, delete, change the schema and read back (DuckDB also updates).
3. Each reads the other's table, and DuckDB writes into PyIceberg's partitioned table.
4. Polaris refuses vended credentials to both clients.
5. With a route out available, the clients look up only `polaris` and `rustfs` and attempt no other connection. A control connection to 192.0.2.1 is seen, so the empty result is not vacuous.
6. No generated secret appears in output or logs.
7. Tables and rows survive a restart of the stack.

Result: **48/48 checks pass** (about 40 s, Linux amd64, Docker Engine 29.9.3, Compose v5.7.1).

## What changed

| File | Change |
|---|---|
| `docs/adr/0006-iceberg-writer.md` | **Proposed.** PyIceberg as the reference writer (bootstrap, smoke tests, Bronze via dlt). DuckDB as the query engine and an optional transformation writer from jobs only. iceberg-rust not a writer. Both clients without access delegation, credentials from files, format version 2. Includes evidence, upstream checks, validation plan and replacement path |
| `spikes/w3-iceberg-writer/` | `run.sh`, `writer.py`, `compose.writer.yaml` (writer client as a second Compose file, profile `spike`), `requirements.in`/`.txt` (hashes), `duckdb-extensions.sha256`, `README.md` |
| `docs/security/telemetry-inventory.md` | Iceberg client row: measured, nothing outbound. DuckDB row: version, extension checksums, write path measured |
| `docs/dependencies/inventory.toml` | New entry for the Python base image of the spike (license watch requires every pinned digest). PyIceberg and DuckDB notes now cite ADR-0006 and the extension checksums |

## Findings

1. **Both candidates work with credential vending off.**
   - PyIceberg needs `header.X-Iceberg-Access-Delegation: ""`; DuckDB needs `ACCESS_DELEGATION_MODE 'none'`.
   - With vended credentials, Polaris answers 403 to both, for create and for load.
2. **Their delete strategies differ, but each reads the other's.**
   - PyIceberg deletes copy-on-write; DuckDB writes positional delete files.
   - PyIceberg 0.12.0 reads DuckDB's deletes and updates correctly.
   - New tables from both are format version 2.
3. **DuckDB extensions can be pre-fetched and verified on the host.**
   - DuckDB then loads them from a read-only directory with auto-install and auto-load off.
   - It also verifies each extension's signature: a one-byte change is refused.
   - The extensions total 83 MB for linux_amd64.
4. **No outbound traffic** from either client during the whole run, including no cloud metadata lookups (region and credentials explicit).
   - Method: a packet capture in the client's network namespace, on a network with a route out, in immediate mode. Without immediate mode the last packets stayed in the capture buffer and the control was missed. That is why the control is part of the check.
   - This fills the "Unknown; measure W3" row for the Iceberg client in `docs/security/telemetry-inventory.md`, and the DuckDB row gets the measured write path.
5. **The writer needs a network with a route out to be observed.** A container that starts on an `internal: true` network gets no default route when a second network is connected, unless `--gw-priority` is set. On the internal network alone, outside connections fail before a packet is sent, so a capture there cannot show them.
6. **No security notices** in OSV.dev for the 28 Python packages at the pinned versions, nor for crate `iceberg` 0.11.0 (2026-12-11).

## Checks run

- `spikes/w3-iceberg-writer/run.sh`: 48/48, repeated three times while the checks were developed.
- Negative controls:
  - a tampered extension fails the SHA-256 check and DuckDB's signature check;
  - before the capture fix, the control connection was not captured and the check failed, as intended.
- `python3 -I tools/license_watch.py`: 0 failures. Two warnings ask to set Polaris and its admin tool to `pinned` now that #16 is on `main`; that bookkeeping goes in a separate PR.
- ShellCheck 0.11.0 on `run.sh`: clean.
- pre-commit (gitleaks): passed on every commit.

## Waiting on the founder

- **Decide D003 by accepting, changing or rejecting ADR-0006.** Until then it stays Proposed. The next W3 deliverables (catalog bootstrap, persistence smoke) follow its proposal: PyIceberg for table creation.
- **Decide how clients on the host reach Polaris** (#16 waiting list). The writer in this spike runs inside the Compose network.
