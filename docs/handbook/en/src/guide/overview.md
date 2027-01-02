# Overview

The state of the whole platform.

| On the screen | Meaning |
|---|---|
| **Tables per layer** | The number of tables in bronze, silver and gold |
| **Last dbt run** | The result of the last dbt run |
| **Results per resource type** | Results for models, tests and so on |
| **Runs recorded** | How many runs are recorded |
| **Problems** | Problems found while reading metadata, or **No problems recorded.** |

If you have not loaded any data yet, run **Retail daily load** on the [Pipelines](pipelines.md) screen.

If you see **Control Plane unavailable**, run `morrow-glow status` to find the service that is not running ([command line reference](cli.md)).
