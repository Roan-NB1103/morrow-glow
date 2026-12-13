# dlt metadata extractor (ADR-0014, second part)

- Date: 2026-12-13
- PR: (draft, number added once opened), branch `claude/m2-dlt-extractor`, **stacked on #57** (`claude/m2-dbt-extractor`): it uses `crates/connector-sdk`, serde and the cargo-deny gate from there. Review and merge #57 first; GitHub then retargets this PR to `main`.
- Scope: roadmap W7 "dbt/dlt metadata extractors", the dlt half: ADR-0014 validation items 3, 5 and 6 for dlt. No new third-party crate, no new Python package.
- Follow-up, its own PR from `main`: the `dbt-runs` volume with retention for the code location (ADR-0014 decision 6, validation item 7).

## Acceptance test

1. After each dlt load that succeeded, `ingest.py` writes a run report (`load.json` and dlt's schema as JSON) into the `dlt-runs` volume, whole or not at all and never replaced; killed or refused loads leave none. `export-runs.sh` copies the reports to the host.
2. Validation item 3: from the run directory of a real load, the dlt extractor emits the pipeline, its 7 Bronze tables (by locator, unresolved) and one `job-run` per load ID.
3. The 7 locators are, byte for byte, the `refers_to` locators that `extract dbt` reports for the demo's dbt project.
4. Validation item 5 for dlt: each refused run directory gives one structured error, exit 1 and nothing on stdout.
5. Validation item 6 for dlt: the same bytes on a second run and inside a network namespace without network; no credential in the reports or the records.

## Design decisions (implementation details inside ADR-0014)

1. **A run report of our own, not dlt's records.** dlt's run trace is a pickle (unpickling runs code) in a working directory that `ingest.py` deletes after each run, and its `LoadInfo` can carry the destination's displayable credentials. `ingest.py` writes `load.json` (format `morrow-glow/dlt-load-report`, version 1) from `LoadInfo`'s load ID, package state and times only, plus what it knows itself (batch, manifest SHA-256, rows and source file per table). The extractor reads it strictly: unknown fields are refused, and a change comes with a new version.
2. **dlt's schema as JSON from `Schema.to_pretty_json()`, not `export_schema_path`.** In dlt 1.33.0 the export writes YAML only (`Pipeline._configure` builds its `SchemaStorageConfiguration` without the format setting). Same content, no YAML parser needed. Recorded as an implementation note in ADR-0014.
3. **`writes` from the schema, rows from the run.** The pipeline `writes` each data table of its schema after the load, by dlt's own rule (`Schema.data_tables(seen_data_only=True)`: not `_dlt*`, a typed column, rows seen), as a dbt model `materializes` its table from the manifest. What one load wrote is on its `runs` relation. A first version recorded only the tables a load wrote; then the day-6 load gave 5 tables, and `raw_stores` and `raw_products` had no `writes` relation in any later load. Recorded as an implementation note in ADR-0014.
4. **Reports only for loads that succeeded.** `ingest.py` writes the report after `raise_on_failed_jobs`. If dlt split one run into several load packages, the command stops with exit 1 and writes no report (the data stays loaded); in the demo each run is one package. Reports of failed loads are a follow-up.
5. **Whole or nothing, never replaced.** Written into a hidden staging directory with `open(..., "x")`, flushed, renamed into place, parent directory flushed. An existing report directory is an error, not overwritten.
6. **A named volume and a one-shot init job.** The `dlt-runs` volume is mounted read-write into the `ingest` container (its only writable place besides the `/tmp` tmpfs). `dlt-runs-init` gives it to user 10010 with mode 0700 before each `load` and `sync`; it runs as root with only `CAP_CHOWN`, no network and only that volume, as `dagster-data-init` does for Dagster.
7. **The reader checks what the writer checks.** Pipeline and schema names follow `^[a-z][a-z0-9_]{0,62}$` on both sides, so a schema name shaped like a path is refused before a file is opened.
8. **`export-runs.sh`** runs `tar` in the `ingest` image as user 10010 (no root on the host), skips hidden staging directories, and extracts into a new or empty directory without the archive's owners and modes.
9. **No retention yet.** A report directory is about 16 KB; the volume keeps all of them.
10. **CLI.** `extract dlt --run-dir DIR --environment NAME [--read-at TIME]`, same output, errors and exit codes as `extract dbt`; the option parsing of both is one function.

## Evidence

- `cargo test --workspace --locked`: 114 passed, 0 failed (7 Docker tests of `doctor` ignored by default): CLI 34 unit, `cli.rs` 6, `extract.rs` 5, `extract_dlt.rs` 5; connector-dbt 4 unit, `demo.rs` 6, `refusals.rs` 10; connector-dlt `demo.rs` 4, `refusals.rs` 7; connector-sdk 12; metadata-core 21. `unshare -rn` is available here, so the no-network tests ran.
- `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets --locked -- -D warnings`: clean. `tools/cargo-deny.sh`: bans, licenses, sources ok (no new crate).
- Negative control: with the name checks removed, `refusals.rs` fails (`values_the_report_may_not_hold`); restored, it passes.
- `python3 -m unittest discover -s demo/ingestion/tests`: 48 OK (9 new: run reports, runs directory checks, summary). ruff clean; mypy "Success: no issues found" with dlt 1.33.0 and pyiceberg 0.12.0 installed from `requirements.txt`.
- `demo/ingestion/tests/integration.sh` (2026-12-13): 92 ok, 0 not ok. New checks: `export-runs.sh` copies the reports; no half-written report in the volume; one complete report per completed load (9), none for the killed or refused loads; each report's load ID, batch, rows, schema and tables agree with the command's output and dlt's schema; no secret value in the reports.
- Fixtures: two run directories from a separate `ingest.sh sync` of the small configuration, copied unchanged (`connectors/dlt/tests/fixtures/demo-2026-12-13/README.md`). All 11 source-file SHA-256 values and both manifest SHA-256 values in the reports match the generator's output for the same configuration.
- `reset.sh --yes` with a `<project>_dlt-runs` volume: exit 1, "not removed: volume mg-resetcheck_dlt-runs"; with the `reset.sh` of #54: removed, exit 0.

## Known limitations

- Reports only for loads that succeeded; no retention.
- `reset.sh` on `main` leaves the `dlt-runs` volume and exits 1 until #54 is merged (`demo/ingestion/README.md`, "Known limitations").
- The report is written by the demo's ingestion code, not by dlt: another dlt pipeline gets no report.
- Columns are sorted by name; dlt's column order is not kept.
- Locators stay `unresolved`; nothing is written to the registry yet.

## Waiting on the founder

- Review and merge #57, then this PR (stacked).
- #54 (`reset.sh` removes every volume of the project) before or with this PR.
- The two implementation notes added to ADR-0014 (schema as JSON; `writes` from the schema).
- Still from #57: moving `.github/workflows-pending/rust.yml` (cargo-deny step) into `.github/workflows/`.
