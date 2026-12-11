# 2026-12-10 — Upstream compatibility spike (Polaris, Iceberg, RustFS)

- **PR:** [#12](https://github.com/Roan-NB1103/morrow-glow/pull/12) (draft), branch `claude/m0-compat-spike`
- **Milestone:** M0, roadmap W2 deliverable "upstream compatibility spike"

## Summary

Throwaway spike in `spikes/w2-iceberg-polaris-rustfs/`: Apache Polaris 1.9.1 as Iceberg REST catalog on RustFS 1.0.7, written and read with PyIceberg 0.12.0. 16 of 16 checks pass, including schema evolution, snapshots and a 24 MiB multipart upload. DuckDB was not tested because `extensions.duckdb.org` is blocked in this environment.

## Findings for W3

Credential vending off (PyIceberg needs `header.X-Iceberg-Access-Delegation: ""`); Polaris takes its secrets from environment variables (needs a file-based route before it joins the Playground); in-memory persistence by default; separate internal and client endpoints.

## Waiting on the founder

- Allow `extensions.duckdb.org` in the development environment's network policy, so the DuckDB part can be tested and the extensions pre-fetched (W4).

## Review 2026-12-11

Founder-requested re-review:

- Re-run in a fresh container: 16 of 16 checks pass (about 22 s; Polaris 329 MiB, RustFS 64 MiB after the round trip).
- **Negative control added** for the log check: Polaris started without bootstrap credentials prints `root principal credentials: <id>:<secret>`, so the check "prints no generated root credentials" can fail and is not vacuous.
- **Signal handling fixed:** the runner trapped INT and TERM with the cleanup function only, so after cleanup the script could resume; now cleanup runs on exit and the signals exit with 130/143.
- ShellCheck 0.11.0 reports SC2016 notes for the intentional single-quoted `sh -c` scripts; disabled file-wide with a reason. Clean otherwise.
