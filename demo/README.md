# Demo pipeline definitions

This directory will hold the demo's pipeline definitions, laid out as in [ADR-0012](../docs/adr/0012-gui-editable-pipeline-definitions.md) section 9, so that the GUI can edit them later.

| Path | Contents | State |
|---|---|---|
| [`generator/`](generator/) | Deterministic synthetic retail data generator: daily batches as JSON Lines, with manifests and ground truth | Implemented; 37 unit tests pass locally; CI workflow staged |
| [`ingestion/`](ingestion/) | Bronze ingestion: dlt with PyIceberg appends each checked batch to Iceberg tables through Polaris | Implemented, with incremental load (`sync` loads each batch file once; `status` reports what Bronze holds); 39 unit tests and the end-to-end test pass locally; the end-to-end test kills two real loads in the middle and checks that the next `sync` completes them without loading anything twice; declarative dlt source configuration for the GUI **planned** |
| [`dbt/`](dbt/) | dbt project (dbt-oss 2.0.15 with DuckDB, Iceberg through Polaris): Silver and Gold models | Silver and Gold implemented: eight incremental Silver models; Gold dimensions (date, store, product, customer SCD Type 2) and facts (order lines, payment events) with local dates in the store's time zone; typed contracts and tests; dbt unit tests for the SCD2 and time-zone edge cases; the end-to-end test compares both layers with the landing files and the generator's ground truth; `scripts/docs.sh` generates the dbt docs site; the metric golden query computes the proposed revenue metrics from Gold, and its recorded result matches the generator's ground truth; no dbt package is used, and a check allows only vendored local packages, so nothing is fetched at run time. Docs in the branch preview **planned (W6)** |
| [`dagster/`](dagster/) | Dagster definitions from Components (`defs.yaml`): the dbt project as assets | Implemented: one asset per dbt model and Bronze table, one asset check per dbt test, all from dbt's manifest; read-only webserver on loopback; runs wait in a queue (one at a time), and a failed run is retried up to twice with only the assets it did not materialize; the end-to-end test passes locally, with an injected fault. The dlt ingestion as assets **planned (W7)** |
| `pipeline.yaml` | Platform file with the layout's schema version | **Planned** |

All demo data is synthetic. See [`generator/DATA-LICENSE.md`](generator/DATA-LICENSE.md) for the data license.
