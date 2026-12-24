# 2026-12-23: Control Plane catalog and table-level lineage endpoint

- **What:** `GET /api/v1/catalog` lists every dbt source and model of the newest dbt run with its layer (schema), kind, materialization and file, plus one edge per dbt `depends_on`, upstream to downstream, and each table's upstream and downstream keys. At most 500 tables (`truncated` when more exist). Documented in the OpenAPI file; the route list stays in the same order as the document's paths.
- **Why:** frame day 3 (re-plan 2026-12-22): the Catalog and Lineage screens need one thin read endpoint over the metadata the dbt connector already extracts (ADR-0014); no query on the data, no new store.
- **Evidence:** `cargo test -p morrow-glow-control-plane` 13 passed, among them the catalog of the demo run fixtures: 7 Bronze sources, 8 Silver and 6 Gold models in layer order, 22 edges, and the dependencies of `customers`, `raw_customers` and `dim_customer_scd2` exactly as the fixture's `manifest.json` (`parent_map`, `child_map`) states them; an empty catalog without a dbt source. clippy and fmt clean.
- **Limits:** table level only; column-level lineage is the spike of #47 and comes later. Bronze tables are the dbt sources; the dlt loads that write them are not yet joined in.
- **PR:** see the pull request that adds this file.
