# Control Plane, part 3: metadata store from the dbt and dlt extractors

Date 2026-12-22 (JST). Draft PR from `claude/m4-control-plane-store`, stacked on part 2 (#83). M4, frame day 1.

`crates/control-plane/src/store.rs` reads the metadata that the API will serve: the ADR-0014 extractors' records (`connectors/dbt`, `connectors/dlt`) of the newest run directories, at most 20 dbt runs (dagster-dbt's `<op>-<7 hex>-<7 hex>/`, newest by modification time) and 100 dlt loads (`<pipeline>/<load id>/`, newest by load id). This is the connector pattern of DataHub and OpenMetadata: connectors read the tools' artifacts, the server keeps the records. The snapshot is in memory and read again only when the set of run directories or their modification times change; the PostgreSQL registry (ADR-0007) replaces it later. A run that cannot be read is listed as a problem (source, directory, error code, artifact) instead of failing the rest. Symbolic links are not followed.

Not wired into the server yet: the next part adds the options (`--dbt-runs` with `--dbt-catalogs`, `--dlt-runs`, `--environment`), the overview endpoint and the OpenAPI document. `Sources` holds the dbt run directories and `catalogs.yml` as one pair, so one cannot be given without the other.

Evidence: `cargo test -p morrow-glow-control-plane`, 3 store tests on copies of the connectors' fixtures of real demo runs (order, ignored directories, cache, a new run read, a broken run reported); clippy `-D warnings` and fmt clean.
