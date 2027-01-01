# 3. Query engine: DuckDB

## Purpose

DuckDB is an SQL database for analysis. It needs no server: it runs inside a program, such as Python or a command line tool. It is good at aggregating many rows.

## Basics

### How people use it

| Situation | Use | Examples |
|---|---|---|
| Ad hoc analysis | SQL directly on local files | Checking a CSV or Parquet file, aggregating in a notebook |
| Transformations in a pipeline | The engine behind dbt and similar tools | Daily table updates, testing models in CI |
| Inside an application | Aggregation behind a screen or an API | Analytics screens, reports |

For ad hoc analysis you can read a file without creating a table.

```sql
select status, count(*) as orders
from 'orders.csv'
group by status
```

### How it differs from other databases

| | DuckDB | PostgreSQL | Snowflake, BigQuery and others |
|---|---|---|---|
| Good at | Analysis (aggregating many rows) | Transactions (reading and writing a few rows) | Analysis at large scale |
| Runs | Inside a program | On a server | In the cloud |
| Limit of computing power | One machine | Mostly one machine | Spread over many machines |

If your data fits on one machine, DuckDB is a strong choice: it is simple and needs little operation. It is not made for business systems that many people update at the same time.

### Compute apart from storage

DuckDB can store data in a file of its own format. It can also work as a **compute engine** that reads and writes Iceberg tables. The data then stays in Iceberg, where other engines can read the same tables.

## Use in morrow-glow

morrow-glow uses DuckDB as a compute engine. The data is stored as Iceberg tables in RustFS, not in DuckDB.

```mermaid
flowchart TB
  U[You] --> ME[Model editor]
  U --> MT[Metrics]
  U --> PL[Pipelines]
  ME -->|your SQL| Q[DuckDB<br/>read only]
  MT -->|SQL written<br/>by MetricFlow| Q
  PL -->|dbt models| W[DuckDB<br/>can write]
  Q -->|reads| T[(Iceberg tables<br/>bronze, silver, gold)]
  W -->|reads and writes| T
  classDef duck fill:#fff1b8,stroke:#b8860b,color:#222
  class Q,W duck
```

| Where | Job | What you can do |
|---|---|---|
| **Model editor** | Runs the SQL you write | **Run any `SELECT`** |
| dbt models | Create and update silver and gold | Save SQL as a model and run it in a pipeline |
| **Metrics** | Aggregates metrics | Choose metrics and filters on the screen, without SQL |

dlt does not use DuckDB to load bronze.

### What you can use

The **Model editor** is where you work with DuckDB directly.

| Action | Possible |
|---|---|
| `SELECT` on bronze, silver and gold tables | Yes |
| DuckDB functions, window functions, `qualify` and so on | Yes |
| Saving a result as a table | Yes, with **Save as model** |
| `INSERT`, `UPDATE`, `DELETE` | No |
| Reading local files or external URLs | No |
| Adding extensions or changing settings | No |
| Connecting from a DuckDB installed on your computer | No (the data ports are not published) |

## Try it

### In morrow-glow

- **Where:** **New query** in the [Model editor](../guide/model-editor.md)
- **Data:** morrow-glow's demo data (after the first pipeline run)
- **Changes:** none (it only reads)

This finds the three largest order lines of each store.

```sql
select store_id, order_item_id, line_amount
from gold.fct_order_items
qualify row_number() over (
    partition by store_id order by line_amount desc, order_item_id
) <= 3
order by store_id, line_amount desc
```

### With DuckDB alone

- **Where:** a practice folder, separate from morrow-glow
- **Data:** three orders made in the code
- **Changes:** none (it has nothing to do with morrow-glow)

```sh
mkdir -p ~/duckdb-practice && cd ~/duckdb-practice
python3 -m venv .venv && . .venv/bin/activate
pip install "duckdb==2.0.1"
```

Save this as `practice.py` and run `python practice.py`.

```python
from pathlib import Path

import duckdb

Path("orders.csv").write_text(
    "order_id,status,amount\n1,paid,1200\n2,paid,800\n3,cancelled,500\n"
)

duckdb.sql("""
    select status, count(*) as orders, sum(amount) as amount
    from 'orders.csv'
    group by status
    order by status
""").show()
```

You aggregated a CSV file without loading it first.

## The code

[Transformation and tests](../implement/dbt.md)

## Official documentation

Version in use: DuckDB 2.0.1

- [Why DuckDB](https://duckdb.org/why_duckdb)
- [SQL introduction](https://duckdb.org/docs/current/sql/introduction)
- [Iceberg extension](https://duckdb.org/docs/2.0/core_extensions/iceberg/catalogs)
