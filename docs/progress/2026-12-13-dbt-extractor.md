# dbt metadata extractor (ADR-0014, first part)

- Date: 2026-12-13
- PR: #57 (draft), branch `claude/m2-dbt-extractor`, from `main` (independent)
- Scope: roadmap W7 "dbt/dlt metadata extractors", the dbt half. ADR-0014 direction approved (comment on #52, #52 merged); the first third-party crates (`serde`, `serde_json`) and a `cargo-deny` gate approved by the founder in chat on 2026-12-13.
- Follow-ups, each its own PR: the dlt extractor (`ingest.py` writes its load report and dlt's schema; stacked on this one because it uses `crates/connector-sdk`), and the `dbt-runs` volume with retention for the code location (ADR-0014 point 6, validation item 7; from `main`).

## Acceptance test

From ADR-0014's validation plan, the items this PR covers:

1. From the artifacts of a real run of the demo (fixtures, synthetic data), the extractor emits exactly the manifest's 14 models and 7 sources and every `depends_on` edge; the edges equal the ones the Dagster webserver served for the same project in the same session.
2. One `job-run` per dbt invocation with its 14 model results, 116 test results and 3 unit test results and their statuses. In the failed run (the fault of #51's test: the writer may not commit to Gold), the 5 Gold models that ran are `error`, the Gold model downstream of them is `skipped`, and the 53 Gold tests are `skipped`; Silver is `success`.
3. Model and source tables are recorded by locator, with the catalog mapped from `lake` to `playground` through `demo/dbt/catalogs.yml`, and marked `unresolved`.
4. Refusals: another schema version, a file over 64 MiB, invalid JSON or UTF-8, a duplicate key, a manifest and run results from different invocations, a symbolic link out of the artifacts directory, a `catalogs.yml` outside the accepted subset. Each gives a structured error on stderr and exit status 1, with nothing on stdout.
5. No network: the extractor runs in a network namespace without interfaces (`unshare -rn`, where the kernel allows it). The same inputs give the same output bytes.
6. `cargo-deny` passes: licenses, bans (only the approved crates and their dependencies), sources (crates.io only); advisories in CI.

## Design decisions (implementation details inside ADR-0014)

1. **Output: JSON Lines.** One record per line, `"record": "resource"` or `"relation"`, sorted by record type, then key (resources) or relation type, source key and target (relations). Attribute maps are written with sorted keys, so the bytes depend only on the inputs.
2. **Read time is an input.** ADR-0014 asks for the read time in each record's provenance and for the same bytes on a second run. `--read-at` (UTC, `YYYY-MM-DDTHH:MM:SSZ`) sets it; without it the current time is used, and only the `read_at` fields differ between two runs.
3. **`catalogs.yml` without a YAML crate.** No YAML crate is approved. The extractor reads a strict subset of YAML that covers dbt's `catalogs.yml`: block mappings and sequences indented with spaces, plain and simply quoted scalars, comments. It refuses anything else (tabs, flow collections, anchors, aliases, tags, block scalars, multiple documents, duplicate keys) instead of guessing. Only `iceberg_rest` catalogs with `config.duckdb.warehouse` map a dbt database to a Polaris catalog; a database without a mapping keeps its locator with no catalog. If the project needs more of YAML, a YAML crate is a founder decision.
4. **Test results live on the `runs` relation of the node they test:** `attached_node` from the manifest, else the test's single dependency; unit tests by `tested_node_unique_id`. Each result keeps its status, `failures` count and timing. dbt's `message` text is not copied: error and test-failure messages can contain data values; they stay in dbt's artifacts and Dagster's run log.
5. **Run outcome:** `error` if any result is `error`, `fail` or `runtime error`, else `success`. dbt's run results have no overall status.
6. **Node kinds:** models, seeds, snapshots and sources are `dbt-model` resources (ADR-0014: "they are nodes of the dbt graph"), with `resource_type` as an attribute. Tests and unit tests are not resources here.
7. **Strict JSON:** `serde_json` refuses comments, trailing commas and invalid UTF-8; maps of the artifacts refuse duplicate keys (a duplicate would otherwise be dropped silently). Unknown fields are ignored, so a dbt release that adds fields still parses; a new schema version is refused.
8. **`cargo-deny`:** `tools/cargo-deny.sh` builds cargo-deny 0.22.3 with `cargo install --locked` from crates.io (the package's own lockfile) into `~/.cache/morrow-glow/` when it is missing (132 s from an empty directory here), then runs it with `deny.toml`. pre-commit's `language: rust` runs `cargo install` without `--locked` (pre-commit 4.7.0, `languages/rust.py`), so the hook is a plain script (`language: script`, called `unsupported_script` in pre-commit 4.x). The hook runs the offline checks (`licenses`, `bans`, `sources`) when a Cargo manifest, the lockfile, `deny.toml` or the script changes; `advisories` needs the RustSec database and runs in CI (`.github/workflows-pending/rust.yml`, before the build). `bans.allow` lists all 11 crates, so a new crate fails the gate until it is listed; yanked crates, wildcard versions and a second version of a crate are refused; crates.io is the only source.
9. **Fixtures:** the artifacts of two runs on 2026-12-13 (`connectors/dbt/tests/fixtures/demo-2026-12-13/`, synthetic data), with `macros` emptied (half of each manifest; the extractor does not read macros). The fixture README records the commands, the reduction and the SHA-256 of the originals.
10. **No crate beyond the two approved.** SHA-256 (provenance) is a small FIPS 180-4 implementation in `crates/connector-sdk/src/sha256.rs`, tested with the FIPS vectors and `sha256sum` values around the block boundaries; UTC timestamps use Howard Hinnant's civil-date algorithms (`time.rs`). Both avoid asking for more crates (`sha2`, `time`, `chrono`); either can be swapped for a crate later if the founder prefers.

## Crates in `Cargo.lock` (all from crates.io, checked 2026-12-13, none yanked)

| Crate | Version | License | Linked into the binaries |
|---|---|---|---|
| serde | 1.0.230 | MIT OR Apache-2.0 | yes |
| serde_core | 1.0.230 | MIT OR Apache-2.0 | yes |
| serde_json | 1.0.157 | MIT OR Apache-2.0 | yes |
| itoa | 1.0.19 | MIT OR Apache-2.0 | yes |
| memchr | 2.8.4 | Unlicense OR MIT | yes |
| zmij | 1.0.23 | MIT | yes |
| serde_derive | 1.0.230 | MIT OR Apache-2.0 | no (proc macro) |
| proc-macro2 | 1.0.107 | MIT OR Apache-2.0 | no (build time) |
| quote | 1.0.47 | MIT OR Apache-2.0 | no (build time) |
| syn | 3.0.10 | MIT OR Apache-2.0 | no (build time) |
| unicode-ident | 1.0.27 | (MIT OR Apache-2.0) AND Unicode-3.0 | no (build time) |

## Evidence

- `cargo test --workspace --locked`: 97 passed, 0 failed (metadata-core 21, connector-sdk 12, connectors/dbt 20, CLI 33 unit, 6 command-line and 5 `extract` end-to-end). `cargo clippy --workspace --all-targets --locked -- -D warnings` and `cargo fmt --all --check`: clean.
- `MG_WRITE_EXPECTED` unset: the extractor's output on both recorded runs equals `success.expected.jsonl` and `failure.expected.jsonl` byte for byte (79 lines each: 21 `dbt-model`, 1 `job-run`, 22 `depends_on`, 14 `materializes`, 7 `refers_to`, 14 `runs`); the same through the CLI (`cmp` with the recorded file).
- Network: inside `unshare -rn` the CLI prints the same records; in that namespace a Python socket reaches neither `140.82.112.3:443` nor `127.0.0.1:80` (errno 101), outside it does.
- `tools/cargo-deny.sh`: `bans ok, licenses ok, sources ok`; `tools/cargo-deny.sh advisories`: `advisories ok`. Negative checks: without `zmij` in `bans.allow`, `error[not-allowed]` and exit 2; without `Unicode-3.0` in the licenses, `licenses FAILED` (unicode-ident) and exit 4.
- `cargo test -p morrow-glow-cli --test doctor_docker -- --ignored` (Docker end-to-end, because `main.rs` changed): 7 passed in three runs; one earlier run, right after the images were pulled, failed `rustfs_image_defaults_fail` after 45.9 s and was not reproduced; its message was not kept, so the cause is not known (likely a slow first start).
- `pre-commit run --all-files`: every hook passed, including the new `cargo-deny` hook. `python tools/license_watch.py --online`: serde, serde_json and cargo-deny licenses match crates.io; 39 entries, 0 failures.

## Known limitations

- Table locators stay `unresolved`; matching them with Polaris tables, and writing the records to the registry, are later deliverables.
- A swap of the artifacts directory for a link, or of a file for a named pipe, while it is being opened is not detected (documented in `artifact.rs`); the extractor is meant for directories that the platform itself writes. A named pipe that is already there is refused before it is opened (found in self-review; without the check the read waited forever, with it the test passes).
- Columns, exposures, metrics and semantic models are not extracted yet.
- Until the founder moves `.github/workflows-pending/rust.yml`, the Rust checks and `cargo-deny` run only locally (pre-commit and by hand); the active `ci.yml` does not build Rust.
- A fresh cloud container builds cargo-deny on the first commit that touches a Cargo file (about two minutes, once per container).

## Waiting on the founder

- Review and merge of this PR.
- Move of `.github/workflows-pending/rust.yml` (now with the `cargo-deny` step and a 30-minute timeout) to `.github/workflows/` (agents cannot write workflows).
