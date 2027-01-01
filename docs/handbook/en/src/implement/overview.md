# How to read this part

Part 3 helps you read morrow-glow's source code, topic by topic. You can see how the ideas of part 2 look in real code.

## Topics and directories

| Page | Content | Directory |
|---|---|---|
| [Loading](ingestion.md) | Loading data with dlt | `demo/ingestion/` |
| [Transformation and tests](dbt.md) | dbt models, tests and metric definitions | `demo/dbt/` |
| [Pipelines](dagster.md) | Dagster assets, jobs and run settings | `demo/dagster/` |
| [Services](compose.md) | Docker Compose, images and the start | `deployments/compose/` |

## Before you read

- Links to files open the `main` branch on GitHub.
- Each page ends with a link to the detailed README for developers, with the reasons for the design, its limits and the test results.
- Changing the source code does not change the running environment. Run `up` again: it builds only the images that changed.
