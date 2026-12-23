# Control Plane, part 4: overview endpoint and OpenAPI document

Date 2026-12-22 (JST). Draft PR from `claude/m4-control-plane-overview`, stacked on part 3 (#85). M4, frame day 1.

- `GET /api/v1/overview`: the environment; table counts per medallion layer (Bronze, Silver, Gold: a table's layer is its schema, from the newest dbt run's models and sources and the tables dlt writes); the dbt run count and the newest run (outcome, command, times, result counts); the dlt load count, pipelines and the newest load; and the problems of the store. A source that is not configured is `null`. The snapshot is read in `spawn_blocking`, off the async runtime.
- `GET /api/v1/openapi.json`: a hand-written OpenAPI 3.1 document of every route, served as is; a test checks that its paths are exactly the router's and its version the crate's (no code generator, so no further dependency).
- Options: `--dbt-runs DIR` with `--dbt-catalogs FILE` (refused alone), `--dlt-runs DIR`, `--environment NAME` (default `playground`).

Evidence: `cargo test -p morrow-glow-control-plane`: 3 overview tests on copies of the connectors' demo fixtures (layer counts 7/8/6, the newest dbt run with 116 passing tests, two dlt loads; a broken run listed; nothing configured), the OpenAPI and HTTP tests and the store tests; clippy `-D warnings` and fmt clean. Served on 127.0.0.1 with the fixtures, `curl /api/v1/overview` gives the same counts.
