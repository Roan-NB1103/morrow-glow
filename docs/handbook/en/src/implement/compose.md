# Services

The code behind the chapters [Storage](../learn/storage.md) and [Docker Compose](../learn/platform.md).

## Compose files

| File | Services |
|---|---|
| [`compose.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/compose.yaml) | PostgreSQL, RustFS, Polaris |
| [`compose.control-plane.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/compose.control-plane.yaml) | Control Plane, web UI |
| [`compose.dagster.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/dagster/compose.dagster.yaml) | The Dagster services, Model editor |
| [`compose.ingest.yaml`](https://github.com/Roan-NB1103/morrow-glow/blob/main/demo/ingestion/compose.ingest.yaml) | The load command for developers |

## Images

Three images, whose names begin with `morrow-glow`, are built on your computer.

| Image | Content | Defined in |
|---|---|---|
| `morrow-glow` | Control Plane, web UI | [`control-plane/Dockerfile`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/control-plane/Dockerfile) |
| `morrow-glow-dagster` | Dagster's API and daemon | [`pipeline/Dockerfile`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/pipeline/Dockerfile) |
| `morrow-glow-pipeline` | dlt, dbt, DuckDB, MetricFlow | The same file |

The engine of the ontology is compiled separately, in the background, and is not part of an image ([`ontology/Dockerfile`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/ontology/Dockerfile)).

## Preparation at the start

Containers that run once prepare everything before the services start.

- [`polaris/db-setup.sh`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/polaris/db-setup.sh): the database for Polaris
- [`dagster/db-setup.sh`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/dagster/db-setup.sh): the database for Dagster
- [`lakehouse/bootstrap.sh`](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/lakehouse/bootstrap.sh): the bucket, the catalog, and the permissions to read and to write

## Worth reading

- **Separate networks:** the services that handle data are on an internal network without access to the outside.
- **Separate permissions:** pipelines use credentials that can write; the Model editor and the metrics use read-only ones.
- **Passing credentials:** generated credentials reach the containers as files, not as environment variables.

## Details

[deployments/compose/README.md](https://github.com/Roan-NB1103/morrow-glow/blob/main/deployments/compose/README.md)
