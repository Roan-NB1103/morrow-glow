# Introduction

morrow-glow is a playground for engineers who are learning the modern data stack. You can try a whole data platform on your own computer, without touching a shared environment at work.

This handbook has three parts.

- **Part 1, Using morrow-glow:** what each screen does, and the command line
- **Part 2, Data engineering basics:** each step from loading to visualization, and the tools used for it
- **Part 3, Inside the code:** how the source code is organised and where to start reading

## Architecture

You work in the web UI in your browser, and every service is reached through the Control Plane. In the lower part of the diagram, data flows from left to right: it is loaded, transformed and aggregated.

```mermaid
flowchart TB
  U((You)) --> WEB[Web UI]
  WEB --> CP[Control Plane]
  CP -->|starts runs| DG[Dagster]
  CP -->|SQL and metrics| ME[Model editor<br/>DuckDB, MetricFlow]
  CP --> ON[Open Ontologies]
  subgraph PIPE[Data flow]
    direction LR
    F[Daily files] -->|dlt| BR[(bronze)]
    BR -->|dbt + DuckDB| SI[(silver)]
    SI -->|dbt + DuckDB| GO[(gold)]
  end
  DG -->|runs the steps in order| PIPE
  ME -->|reads| PIPE
```

Bronze, silver and gold are tables in the Iceberg format. Their files are in RustFS, and Polaris knows where each table is.

| Component | Role | Explained in |
|---|---|---|
| Web UI, Control Plane | The screens, and the calls to each service | [The screens](guide/screens.md) |
| dlt | Loads files | [Chapter 1](learn/ingestion.md) |
| RustFS, Iceberg, Polaris | Store and manage tables | [Chapter 2](learn/storage.md) |
| DuckDB | Runs SQL | [Chapter 3](learn/duckdb.md) |
| dbt | Manages transformations and tests | [Chapter 4](learn/transformation.md), [Chapter 6](learn/quality.md) |
| Dagster | Manages the order of work, and failures | [Chapter 7](learn/orchestration.md) |
| MetricFlow | Writes the SQL for metrics | [Chapter 9](learn/semantic-layer.md) |
| Open Ontologies | Manages business concepts (preview) | [Chapter 11](learn/ontology-agents.md) |
| Docker Compose | Starts all services | [Chapter 12](learn/platform.md) |

## Where to start

| You want to | Read |
|---|---|
| See it run | The [tutorial](guide/tutorial.md) |
| Look up a screen | [The screens](guide/screens.md), then the page of that screen |
| Learn from the basics | [The big picture](learn/overview.md), then the chapters in order |
| Read the source code | [How to read this part](implement/overview.md) |

The chapters of part 2 share one structure: purpose, place in the whole, basics, use in morrow-glow, try it, the code, and official documentation.

"Try it" always says where you work, which data you use, and what it changes in morrow-glow.

| Place | Meaning |
|---|---|
| **In morrow-glow** | The running web UI with morrow-glow's demo data |
| **In a practice folder** | A folder and a Python virtual environment of their own. Your clone of the repository is not changed |

## Version

This handbook describes v0.1.0 (preview). Features that do not exist yet are mentioned with the version they are planned for. Words in **bold** are the names on the screen.

The tools keep changing. This handbook explains the ideas; for current details, follow the official documentation at the end of each chapter. The links were checked on 2027-01-01.

> v0.1.0 is for learning and local development only. Do not load data about real people or business data.
