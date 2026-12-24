# dbt metadata extractor

Status: preview (ADR-0014, direction approved). Reads the artifacts of one dbt invocation and returns records for the registry; nothing is written anywhere yet. Run it with the CLI: `morrow-glow extract dbt` (`apps/cli/README.md`).

## What it reads

| File | Required | Checked |
|---|---|---|
| `<target dir>/manifest.json` | yes | `dbt_schema_version` is `https://schemas.getdbt.com/dbt/manifest/v12.json` |
| `<target dir>/run_results.json` | no (a parse-only directory has none) | `dbt_schema_version` is `…/run-results/v6.json`; same `invocation_id` as the manifest; each result's `timing` phases are `compile` or `execute`, each at most once, with times `YYYY-MM-DDTHH:MM:SS[.fraction]Z` (up to 9 fraction digits), none ending before it starts |
| the project's `catalogs.yml` | yes | only `type: iceberg_rest` entries with `config.duckdb.warehouse`; maps dbt's database name (`lake`) to the warehouse (`playground`) |

Nothing else in the target directory is opened (not `trace.pickle`, not `private/`). Each file must be a regular file inside the directory given (symbolic links are followed only if they stay inside), at most 64 MiB (`catalogs.yml`: 1 MiB), UTF-8 and strict JSON; a repeated key anywhere in the JSON is refused. `catalogs.yml` is read with a small YAML subset parser (block mappings and sequences, plain and quoted scalars, comments); anchors, tags, flow collections, block scalars and multiple documents are refused rather than guessed. No network access, no third-party YAML library.

## What it returns

Records, sorted, one JSON object per line (the format of `connector-sdk`'s `Records::to_json_lines`):

- a `dbt-model` resource for each model, seed, snapshot and source: `dbt-model:v1:<environment>/<project>/<unique_id>`, with name, package, fqn, file path, database, schema, alias or identifier, relation name, materialization, checksum and, for models with columns declared in YAML, their names (`columns`, sorted; what the project declares, not a reading of the table);
- `depends_on` relations between them, as the manifest declares (a dependency on a node that is not in the manifest is refused);
- `materializes` relations from models, seeds and snapshots (not ephemeral models) and `refers_to` relations from sources to their tables, recorded by locator (`catalog`, `namespace`, `name`) and marked `"resolution": "unresolved"`; matching them with the catalog's tables is a later step (ADR-0014). A database that `catalogs.yml` does not map gives a locator without a catalog;
- if `run_results.json` is present: one `job-run` resource, `job-run:v1:<environment>/dbt/<invocation_id>`, with the command, the outcome (`error` if any result is `error`, `fail` or `runtime error`, else `success`), counts by resource type and status, and timings; and a `runs` relation from it to each node that ran or was tested, with status, timings and the results of the node's tests. A node's `started_at` and `completed_at` are the earliest start and latest end over its phases, compared by value (dbt Core writes 6 fraction digits, dbt-oss 9); its `timing` lists each phase as dbt records it, so that ADR-0015's rule can take the `execute` window.

A test is attached to the node in its `attached_node`, else to the single node it depends on, else (unit tests) to `tested_node_unique_id`; tests that fit none are listed in the run's `unattached_tests`. dbt's `message` texts are never copied, because error and test-failure messages can contain data values.

Every record carries its provenance: artifact name, SHA-256 of the bytes read, schema version, `dbt` and its version, and the read time.

```json
{"record":"relation","type":"materializes","from":"dbt-model:v1:playground/mg_retail/model%2Emg_retail%2Ecustomer_versions","to":{"table":{"catalog":"playground","namespace":["silver"],"name":"customer_versions"},"resolution":"unresolved"},"attributes":{"dbt_database":"lake","materialized":"incremental"},"provenance":[{"artifact":"catalogs.yml","sha256":"f1e5…5675","read_at":"2026-12-13T13:00:00Z"},{"artifact":"manifest.json","sha256":"dc92…9141","schema_version":"https://schemas.getdbt.com/dbt/manifest/v12.json","tool":"dbt","tool_version":"2.0.15","read_at":"2026-12-13T13:00:00Z"}]}
```

(SHA-256 values shortened here.)

## Errors

The whole extraction fails on the first problem; no partial output. The error has a code (`not_found`, `outside_directory`, `too_large`, `not_utf8`, `invalid_json`, `duplicate_key`, `schema_version`, `inconsistent`, `invalid_value`, `unsupported_yaml`, …), the artifact and a message.

## Verified

On 2026-12-13, against artifacts of two real runs of the demo (dbt-oss 2.0.15 under Dagster, `tests/fixtures/demo-2026-12-13/README.md`): a successful `build` and one where the Gold models failed because the writer's privileges covered the `silver` namespace only (the fault of `demo/dagster/tests/integration.sh` step 8). `tests/demo.rs` checks the graph against the manifest and against Dagster's own asset graph of the same run, the statuses and test results of both runs, the table locators, the provenance, that no absolute path or `message` text leaks, and that the output is byte-for-byte the recorded `*.expected.jsonl`. `tests/refusals.rs` checks each refusal above.

## Not done yet (planned)

- Resolving table locators against the Polaris catalog.
- Writing the records to the registry (PostgreSQL).
- Columns, exposures, metrics and semantic models from the manifest.
- The `dbt-runs` volume that keeps the target directory of each run (ADR-0014 validation item 7); today the demo's runs live in a temporary directory inside the Dagster container.
