# R0: values shared by Python and Rust, read from config/defaults.env

- PR: (opened with this file), on `claude/r0-python-shared`
- Summary: the founder chose option B on 2026-12-27: Python reads `config/defaults.env` itself (ADR-0022 decision 3, revised). Three values that Python and Rust both check were written twice; they now live once in the file, under a new unit `_CHARS`: `MG_DLT_NAME_MAX_CHARS` 63 (`demo/ingestion/ingest.py` `NAME`, `connectors/dlt`), `MG_DBT_RUN_DIR_HEX_CHARS` 7 and `MG_DBT_OP_NAME_MAX_CHARS` 128 (`demo/dagster/scripts/dbt_runs.py` `RUN_DIR`, `crates/control-plane/src/store.rs`). Each script finds the nearest `config/defaults.env` above its path; the pipeline image copies the file to `/opt/morrow-glow/config/`.
- Evidence (measured 2026-12-27): `cargo clippy --workspace --all-targets -D warnings` clean, `cargo test --workspace` 173 passed (the defaults test checks two of the new constants against the file); ingestion tests 111 passed in the pipeline image with `config` mounted beside `demo`; `test_dbt_runs.py` 11 passed; in the built image `ingest.NAME` is `^[a-z][a-z0-9_]{0,62}$` as before and `dbt_runs.py --help` runs.
- Known limitation: a copy of a script outside the repository and the image finds no file and stops with "no config/defaults.env above ...".
- Waits on the founder: review.
