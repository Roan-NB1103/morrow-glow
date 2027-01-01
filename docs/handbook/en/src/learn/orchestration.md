# 7. Orchestration: Dagster

## Purpose

Orchestration runs loads, transformations and tests in the right order, reliably. As the work grows, it becomes hard to manage the order and the failures by hand.

## Place in the whole

Dagster manages every run, from loading to transformation and tests.

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  U[Pipelines screen] -->|Run now| CP[Control Plane] --> D[Dagster]:::focus
  D --> A[dlt<br/>loads bronze]
  A --> B[dbt<br/>updates and tests silver]
  B --> C[dbt<br/>updates and tests gold]
  D --> H[(PostgreSQL<br/>run history)]
```

## Basics

In Dagster you define the data you want to produce rather than a list of steps.

| Term | Meaning |
|---|---|
| Asset | Something you produce, such as a table or a file |
| Materialize | Create or update an asset |
| Asset check | A test of an asset's quality |
| Job | A group of assets that run together |
| Schedule | Runs at fixed times |
| Run | One execution of a job |

In operation, being ready for failures matters.

- **Retries** run failed work again, in case the problem was temporary.
- **Concurrency limits** keep two runs from writing to the same table.
- **Timeouts** end work that never finishes.

## Use in morrow-glow

- The dlt load and each dbt model are assets. dbt tests become asset checks.
- One run works at a time. A failed run is retried up to twice, starting from the asset that failed.
- A run that takes more than 30 minutes counts as failed.

You use the [Pipelines](../guide/pipelines.md) screen rather than Dagster's own. Schedules are planned for v1.0.0.

## Try it

### In morrow-glow

- **Where:** the [Pipelines](../guide/pipelines.md) screen
- **Data:** morrow-glow's demo data
- **Changes:** updates the bronze, silver and gold tables (no duplicates if you run it again)

1. Choose **Run now** under **Retail daily load**.
2. Open the log while it runs, and see how the load, silver and gold follow each other.
3. See that tests (asset checks) run after each table is updated.

You do not need to edit morrow-glow's own Dagster definitions in `demo/dagster/`.

### With Dagster alone

A small example to see Dagster's screens and how the code is written.

- **Where:** a practice folder, separate from morrow-glow. Do not put it inside your clone of the repository
- **Data:** two amounts written in the code
- **Changes:** none (it has nothing to do with morrow-glow)

```sh
mkdir -p ~/dagster-practice && cd ~/dagster-practice
python3 -m venv .venv && . .venv/bin/activate
pip install "dagster==1.13.33" "dagster-webserver==1.13.33"
mkdir -p dagster_home
printf 'telemetry:\n  enabled: false\n' > dagster_home/dagster.yaml   # sends no usage data
export DAGSTER_HOME="$PWD/dagster_home"
```

Save this as `practice.py`.

```python
import dagster as dg


@dg.asset
def raw_orders() -> list[int]:
    return [1200, 800]


@dg.asset
def total_amount(raw_orders: list[int]) -> int:
    return sum(raw_orders)


@dg.asset_check(asset=total_amount)
def total_is_positive(total_amount: int) -> dg.AssetCheckResult:
    return dg.AssetCheckResult(passed=total_amount > 0)


if __name__ == "__main__":
    dg.materialize([raw_orders, total_amount, total_is_positive])
```

`total_amount` takes `raw_orders` as an argument. From the name of the argument Dagster knows that it must run `raw_orders` first.

Run it on the command line:

```sh
python practice.py
```

To use Dagster's screens instead, run this and open <http://127.0.0.1:3000>. On the **Assets** screen select both assets and choose **Materialize**. Press `Ctrl+C` to stop.

```sh
dagster dev -f practice.py -h 127.0.0.1 -p 3000
```

## The code

[Pipelines](../implement/dagster.md)

## Official documentation

Version in use: Dagster 1.13.33

- [Concepts](https://docs.dagster.io/getting-started/concepts)
- [Assets](https://docs.dagster.io/guides/build/assets)
- [Asset checks](https://docs.dagster.io/guides/test/asset-checks)
- [Schedules](https://docs.dagster.io/guides/automate/schedules)
- [Dagster & dbt](https://docs.dagster.io/integrations/dbt)
