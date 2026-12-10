# 2026-12-10 — Upstream compatibility spike (Polaris, Iceberg, RustFS)

- **PR:** [#12](https://github.com/Roan-NB1103/morrow-glow/pull/12) (draft), branch `claude/m0-compat-spike`
- **Milestone:** M0, roadmap W2 deliverable "upstream compatibility spike"

## Summary

Throwaway spike in `spikes/w2-iceberg-polaris-rustfs/`: Apache Polaris 1.9.1 as Iceberg REST catalog on RustFS 1.0.7, written and read with PyIceberg 0.12.0. 16 of 16 checks pass, including schema evolution, snapshots and a 24 MiB multipart upload. DuckDB was not tested because `extensions.duckdb.org` is blocked in this environment.

## Findings for W3

Credential vending off (PyIceberg needs `header.X-Iceberg-Access-Delegation: ""`); Polaris takes its secrets from environment variables (needs a file-based route before it joins the Playground); in-memory persistence by default; separate internal and client endpoints.

## Waiting on the founder

- Allow `extensions.duckdb.org` in the development environment's network policy, so the DuckDB part can be tested and the extensions pre-fetched (W4).
