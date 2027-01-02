# Transformation and tests

The code behind the chapters [DuckDB](../learn/duckdb.md), [dbt](../learn/transformation.md), [Data modelling](../learn/modeling.md), [Data quality](../learn/quality.md) and [Semantic layer](../learn/semantic-layer.md).

## Directories

| Place | Content |
|---|---|
| [`dbt_project.yml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/dbt_project.yml) | Settings of the whole project, such as how tables are updated and their schemas |
| [`catalogs.yml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/catalogs.yml) | The connection to the Iceberg catalog (Polaris) |
| [`models/silver/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/models/silver) | Models that clean bronze |
| [`models/gold/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/models/gold) | Facts and dimensions |
| [`data-tests/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/data-tests) | Custom tests written in SQL |
| [`macros/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/macros) | SQL that several models share |
| [`editor/`](https://github.com/Roan-NB1103/morrow-glow/tree/main/demo/dbt/editor) | The service behind the Model editor and the metrics |

## Models to read first

| To learn about | File |
|---|---|
| Removing duplicates and converting types | [`silver/orders.sql`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/silver/orders.sql) |
| The fact of a star schema | [`gold/fct_order_items.sql`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/gold/fct_order_items.sql) |
| SCD type 2 | [`gold/dim_customer_scd2.sql`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/gold/dim_customer_scd2.sql) |
| Tests and metric definitions | [`gold/_gold_models.yml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/gold/_gold_models.yml) |
| Unit tests | [`gold/_gold_unit_tests.yml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/models/gold/_gold_unit_tests.yml) |

## Worth reading

- **Updating without dropping tables:** the pipeline has no permission to drop a table. Models are `incremental` and apply changes to the existing table.
- **The day at the store:** times are stored in UTC, and dates for aggregation are converted to the store's time zone. This puts orders around midnight on the right business day.
- **Declared types:** the type of every column is declared in YAML, and a difference from the SQL is an error.
- **Generated documentation:** [`dbt_docs.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/scripts/dbt_docs.py) runs `dbt docs generate` at the start, after each pipeline run and after a model is saved. See [Reading the dbt docs](../guide/dbt-docs.md).

## Details

[demo/dbt/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dbt/README.md)
