# dbt metadata extractor (ADR-0014, first part)

- Date: 2026-12-13
- PR: draft, branch `claude/m2-dbt-extractor`, from `main` (independent)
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
8. **`cargo-deny`:** installed with `cargo install cargo-deny --version 0.22.3 --locked` (crates.io, the package's own lockfile; 164 s, 128 crates). pre-commit's `language: rust` runs `cargo install` without `--locked` (pre-commit 4.7.0, `languages/rust.py`), so it is not used. The pre-commit hook runs the offline checks (`licenses`, `bans`, `sources`); `advisories` needs the RustSec database and runs in CI (`.github/workflows-pending/rust.yml`). `bans.allow` lists every crate, so a new crate fails the gate until it is listed.
9. **Fixtures:** the artifacts of two runs on 2026-12-13 (`connectors/dbt/tests/fixtures/demo-2026-12-13/`, synthetic data), with `macros` emptied (half of each manifest; the extractor does not read macros). The fixture README records the commands, the reduction and the SHA-256 of the originals.

## Waiting on the founder

- Review and merge of this PR.
- Move of the `cargo-deny` step in `.github/workflows-pending/rust.yml` to `.github/workflows/` (agents cannot write workflows).
