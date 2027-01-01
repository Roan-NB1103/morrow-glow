# 1. Loading: dlt

## Purpose

Loading brings data from files, APIs and databases to the platform. Doing it once is easy. Doing it every day without duplicates or gaps takes some care.

dlt is a library for writing loads in Python. It works out the structure of the data, creates the tables and keeps track of what was loaded.

## Place in the whole

dlt reads the daily files and writes them to the bronze tables.

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  F[Daily files<br/>data/local/landing] --> D[dlt]:::focus
  D --> B[(bronze)]
  B --> S[(silver)] --> G[(gold)]
  DG[Dagster] -. runs .-> D
```

## Basics

| Term | Meaning |
|---|---|
| Resource | A unit of data to load, usually one table |
| Source | A group of resources |
| Destination | Where the data goes |
| Pipeline | The process that moves data from a source to a destination |

`write_disposition` says how to write.

| Value | What it does | Good for |
|---|---|---|
| `append` | Adds to the existing data | Logs, change history |
| `replace` | Replaces everything | Small reference tables |
| `merge` | Updates rows with the same key and adds the others | Data that changes |

Loading only what is new since the last time is called **incremental loading**. It saves time and load when there is a lot of data.

## Use in morrow-glow

- Daily files are added to bronze with `append`, so the whole history of changes is kept.
- Before a load, the content and row count of each file are checked against a manifest, a list of the files.
- Files that were loaded before are left out, so running a load again makes no duplicates.

## Try it

### In morrow-glow

- **Where:** the [Pipelines](../guide/pipelines.md) screen
- **Data:** morrow-glow's demo data
- **Changes:** updates the bronze, silver and gold tables (no duplicates if you run it again)

Run **Retail daily load**, then run this query in the [Model editor](../guide/model-editor.md). It shows how many rows came from each file.

```sql
select _mg_source_file, count(*) as row_count
from bronze.raw_orders
group by _mg_source_file
order by _mg_source_file
```

Run **Retail daily load** again: the numbers stay the same.

### With dlt alone

- **Where:** a practice folder, separate from morrow-glow
- **Data:** two orders written in the code
- **Changes:** none (it has nothing to do with morrow-glow)

```sh
mkdir -p ~/dlt-practice && cd ~/dlt-practice
python3 -m venv .venv && . .venv/bin/activate
pip install "dlt[duckdb]==1.33.0"
export RUNTIME__DLTHUB_TELEMETRY=false   # sends no usage data
```

Save this as `practice.py` and run `python practice.py`.

```python
import dlt

orders = [
    {"order_id": 1, "status": "placed", "amount": 1200},
    {"order_id": 2, "status": "paid", "amount": 800},
]

pipeline = dlt.pipeline(
    pipeline_name="practice",
    destination="duckdb",
    dataset_name="bronze",
)
info = pipeline.run(orders, table_name="orders", write_disposition="append")
print(info)
```

The result is in `practice.duckdb` in the same folder. After two runs, `bronze.orders` has 4 rows, because `append` does not look for duplicates. If loading the same data twice gives the same result, the load is **idempotent**. This is one of the most important properties of a load.

## The code

[Loading](../implement/ingestion.md)

## Official documentation

Version in use: dlt 1.33.0

- [Introduction](https://dlthub.com/docs/intro)
- [How dlt works](https://dlthub.com/docs/reference/explainers/how-dlt-works)
- [Resource](https://dlthub.com/docs/general-usage/resource)
- [Incremental loading](https://dlthub.com/docs/general-usage/incremental-loading)
- [Schema contracts](https://dlthub.com/docs/general-usage/schema-contracts)
