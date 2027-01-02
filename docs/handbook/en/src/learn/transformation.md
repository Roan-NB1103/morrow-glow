# 4. Transformation: dbt

## Purpose

Transformation turns loaded data into a form that is ready for analysis.

dbt manages transformations written in SQL. It works out the order, creates the tables, runs the tests and documents the result.

## Place in the whole

dbt manages the SQL and its order, and leaves the computing to [DuckDB](duckdb.md).

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  M[Models<br/>SQL files] --> D[dbt<br/>resolves dependencies]:::focus
  D -->|CREATE and MERGE| E[DuckDB<br/>computes]
  B[(bronze)] --> E
  E --> S[(silver and gold)]
  DG[Dagster] -. runs .-> D
```

## Basics

### Models and `ref()`

In dbt you write one `SELECT` statement in one file. This is a **model**. You do not write `CREATE TABLE`.

```sql
select
    store_id,
    count(*) as orders
from {{ ref('orders') }}
group by store_id
```

You refer to another model with `{{ ref('model_name') }}`. From these references dbt knows what depends on what, and runs the models in the right order.

### Materializations

A materialization says how the result of a model is stored.

| Kind | What it does |
|---|---|
| `view` | Stores only the query, and computes when it is read |
| `table` | Builds the whole table again on each run |
| `incremental` | Applies only new or changed data |
| `ephemeral` | Stores nothing, and is inserted into the SQL that refers to it |

### The latest row with a window function

Finding the latest state in a history of changes is a very common task.

```sql
select order_id, status, updated_at
from (values
    (1, 'placed',  date '2026-12-01'),
    (1, 'shipped', date '2026-12-03'),
    (2, 'placed',  date '2026-12-02')
) as t(order_id, status, updated_at)
qualify row_number() over (partition by order_id order by updated_at desc) = 1
```

The result has two rows: order 1 is `shipped` and order 2 is `placed`.

### Generated documentation

Descriptions of models and columns go into `description` in a YAML file.

```yaml
models:
  - name: orders
    description: One row per order, with its latest status
    columns:
      - name: order_id
        description: Identifies the order
```

`dbt docs generate` makes a site from these descriptions, the SQL, the tests and the dependencies.

## Use in morrow-glow

- The standard silver and gold models are `incremental`. Most use `merge`; `gold.dim_customer_scd2` replaces the history of each customer that changed.
- Your own models replace all rows on each run.
- SQL you save in the **Model editor** becomes a dbt model. Table names such as `silver.orders` are turned into dbt references for you.
- dbt's documentation is generated for you. **dbt docs** in the menu opens it in a new tab, with the description, SQL, columns and lineage of each model. [Reading the dbt docs](../guide/dbt-docs.md) introduces it.

## Try it

- **Where:** the [Model editor](../guide/model-editor.md) of morrow-glow
- **Data:** the three example rows inside the query
- **Changes:** none (it only reads)

Paste the query for the latest row into **New query** and run it. Then remove the `qualify` line, run it again and compare.

## The code

[Transformation and tests](../implement/dbt.md)

## Official documentation

Version in use: dbt-oss 2.0.15

- [SQL models](https://docs.getdbt.com/docs/build/sql-models)
- [ref](https://docs.getdbt.com/reference/dbt-jinja-functions/ref)
- [Incremental models](https://docs.getdbt.com/docs/build/incremental-models)
- [Documentation](https://docs.getdbt.com/docs/build/documentation)
