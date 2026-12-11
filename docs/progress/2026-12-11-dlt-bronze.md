# W5: dlt ingestion into Bronze Iceberg tables through Polaris

- Date: 2026-12-11
- PR: [#35](https://github.com/Roan-NB1103/morrow-glow/pull/35) (draft), stacked on [#34](https://github.com/Roan-NB1103/morrow-glow/pull/34) (it reads the generator's batches)
- Milestone: M2 (approved), roadmap W5, third deliverable

## Acceptance test

1. `ingest.py load` appends one generated batch to `bronze.raw_<table>` for the seven source tables. It uses dlt 1.33.0 with PyIceberg 0.12.0, through Polaris as the least-privilege writer `mg_writer`, with no credential vending.
2. After all batches are loaded once, a check as the read-only principal `mg_reader` finds:
   - exactly the seven tables, Iceberg v2, under the bucket location;
   - each table's row count equal to the generator's ground truth;
   - every landing line exactly once, equal to its row, with matching provenance columns;
   - source columns only as `string` or `long` (no guessed types).
3. A batch whose file differs from its manifest is refused before anything is loaded (exit 1). A wrong catalog secret stops the load (exit 2). Neither loads anything.
4. dlt's telemetry is off: every load reports the setting false and the tracker inactive. dlt uses simplejson, and orjson is not installed. A packet capture with a positive control shows no lookup or connection outside the stack.
5. No secret value appears in any output or in the stack's logs. Packages are installed from hashes. The container runs read-only mounted, unprivileged, on the internal network only.
6. The configuration is validated strictly; the committed JSON Schema matches the validator. Unit tests cover the checks without dlt.

## Result

All six hold on linux/amd64:

- `demo/ingestion/tests/integration.sh`: 0 failures (77 checks). The capture saw DNS lookups only of `polaris` and `rustfs`, and the control connection to 192.0.2.1.
- 27 unit tests pass on Python 3.11.15, 3.12.13, 3.13.18 and 3.14.6. ruff, and mypy `--strict`, pass.
- dlt telemetry, measured without network: the default is on (endpoint `telemetry.scalevector.ai`). Each of the two switches alone turns it off.
- `tools/license_watch.py`: 30 entries, 0 failures.

## Findings

- dlt keeps its bookkeeping (`_dlt_loads`, `_dlt_pipeline_state`, `_dlt_version`) as plain files under the bucket location, outside the catalog.
- Each table is its own Iceberg commit. A failure in the middle of a load can leave some tables appended and others not (seen during development with a schema conflict).
- dlt detects ISO timestamps by default and would have typed timestamp strings. The detection is switched off, so Bronze keeps the values as they arrived.
- `dlt[pyiceberg]` also installs pyiceberg-core 0.11.0 (Apache-2.0, iceberg-rust bindings).
- dlt depends on orjson. orjson 3.13.0, its latest release, has four published advisories without a fixed version (PYSEC-2026-4403 to PYSEC-2026-4406, read from PyPI on 2026-12-11). orjson is left out of the lock, and dlt is set to simplejson (`DLT_USE_JSON`). The end-to-end test checks that every load used simplejson and that orjson is not importable. The other 67 pins, and the Python pins on `main`, have no published advisory on PyPI.

## What is in the PR

- `demo/ingestion/`: `ingest.py`, `bronze.toml` and its schema, `.dlt/config.toml`, the locked requirements, the Compose service, scripts, tests and README.
- `.pre-commit-config.yaml`: the ingestion unit tests run on commits that change `demo/ingestion/` or `demo/generator/`.
- `.github/workflows-pending/demo.yml`: the staged workflow also runs the ingestion unit tests.
- `docs/dependencies/inventory.toml`: dlt and PyIceberg pinned; the Python 3.13 image entry also lists the ingestion's Compose files.
- `docs/security/telemetry-inventory.md`: dlt row measured, PyIceberg row updated.
- `docs/adr/0006-iceberg-writer.md`: the dlt part of validation item 5.
- `README.md` and `demo/README.md`: the new state.

## Limitations

- Loading a batch twice duplicates its rows. Batch tracking is the next deliverable (incremental load).
- The S3 credentials are RustFS's root keys, as for Polaris; a least-privilege RustFS user is planned.
- The end-to-end test is not in CI yet, and linux/arm64 is not tested.

## Waiting on the founder

- Review this PR after #34 (it is based on #34's branch).
- As in #34: D005 (data license) and moving the staged `demo.yml` workflow.
