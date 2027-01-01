# Pipelines

The code behind the chapter [Orchestration: Dagster](../learn/orchestration.md).

## The services

```mermaid
flowchart LR
  CP[Control Plane] -->|starts runs| W[dagster-webserver-ops]
  W --> DB[(PostgreSQL<br/>run history)]
  DM[dagster-daemon] -->|starts queued runs| C[dagster-code<br/>runs dlt and dbt]
  DB --- DM
  W --> C
```

| Service | Role |
|---|---|
| `dagster-webserver-ops` | The API that starts runs and reports their state |
| `dagster-daemon` | Manages the queue, retries and timeouts |
| `dagster-code` | Provides the asset definitions and runs dlt and dbt |

## Main files

| File | Content |
|---|---|
| [`definitions.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/src/mg_dagster/definitions.py) | The job `retail_daily` and its schedule |
| [`bronze.py`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/src/mg_dagster/bronze.py) | The dlt load as assets |
| [`defs/dbt/defs.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/src/mg_dagster/defs/dbt/defs.yaml) | Reads the dbt project as assets |
| [`instance/dagster.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/instance/dagster.yaml) | Concurrency, retries and timeouts |
| [`compose.dagster.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/compose.dagster.yaml) | How the services start |

## Worth reading

- **dbt models are picked up automatically:** dagster-dbt turns models into assets and tests into asset checks. A new model needs no Dagster code.
- **Retry from the failure:** with `dagster/retry_strategy: FROM_ASSET_FAILURE`, assets that succeeded do not run again.
- **A schedule that is off:** a daily schedule at 6:00 UTC is defined but stays off until v1.0.0.

## Details

[demo/dagster/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/README.md)
