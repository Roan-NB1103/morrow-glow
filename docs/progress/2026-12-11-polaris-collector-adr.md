# 2026-12-11 — ADR-0008: Polaris collector and table inspection (M1 / W4)

- **PR:** [#23](https://github.com/Roan-NB1103/morrow-glow/pull/23) (draft), branch `claude/m1-polaris-collector-adr`, from `main`. It is independent of #20–#22. The ADR refers to ADR-0007, which is proposed in #20.
- **Milestone:** M1, roadmap W4 deliverables "snapshot/schema inspection" and "Polaris collector prototype". M1 is approved (`docs/status.md` on `main`).
- **Why an ADR first:** ADR-0001 requires an ADR with upstream verification before an adapter is written. The collector also brings the first third-party Rust crates. So this PR proposes; the implementation follows once the founder decides.

## Acceptance test (for this PR)

1. Every upstream claim the design relies on is measured against the pinned Polaris 1.9.1 or read from a named source with a date:
   - the API calls and their responses;
   - pagination;
   - the least-privilege principal;
   - the crate versions and licenses.
2. The ADR states a validation plan that the implementation PR must pass. It also covers the open host-access question for this component.

## What changed

| File | Change |
|---|---|
| `docs/adr/0008-polaris-collector.md` | New ADR (Proposed) |
| `docs/adr/0001-architecture.md` | `connector-sdk` and `connectors/` rows point to ADR-0008 |

## Evidence

Measured on 2026-12-11. The setup:
- a throwaway Playground (`main` at c79a793; project `mg-col`);
- a probe in `python:3.13-slim` (the pinned digest of the spikes) on the internal network;
- a principal created for the probe, with `NAMESPACE_LIST`, `NAMESPACE_READ_PROPERTIES`, `TABLE_LIST` and `TABLE_READ_PROPERTIES` only.

Results:
- list namespaces 200; get namespace 200; list tables 200;
- `pageSize=1&pageToken=` returns one table and a token, and the token returns the second table with a null token;
- load 200 with standard table metadata and no storage credentials; `HEAD` 204;
- commit 403; vended load 403;
- `/v1/config` 200, with prefix `playground` and namespace separator `%1F`.

The project was removed afterwards (0 containers, 0 volumes). The root secret was passed to the probe as a read-only file and deleted after the run.

Crates (crates.io API, 2026-12-11): `ureq` 3.6.0, `serde` 1.0.230 and `serde_json` 1.0.157, all `MIT OR Apache-2.0`. A scratch project with `ureq` (no default features, `json`), `serde` and `serde_json` resolves to about 20 crates. `cargo tree` and `cargo metadata` show only MIT, Apache-2.0, Unicode-3.0 and `Unlicense OR MIT` licenses.

## Decisions requested

These are in the ADR. In short:
- a `CatalogSource` trait;
- a `connectors/polaris` adapter;
- a metadata-only principal `mg_collector` created by the bootstrap;
- the collector runs only inside the internal network;
- `ureq` without TLS, with `serde`/`serde_json`;
- `cargo-deny` added with these first crates;
- JSON output for W4, with registry persistence later.

## Limitations

- The ADR refers to ADR-0007's keys. If #20 changes, the mapping section follows.
- Nested namespaces were not measured; the validation plan requires them.
- `reqwest` was not evaluated in detail.

## Waiting on the founder

- Accept, change or reject ADR-0008. The implementation (connector-sdk trait, Polaris adapter, `inspect` command, `mg_collector` in the bootstrap, `cargo-deny`) starts after that.
