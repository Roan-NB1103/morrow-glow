# Contents

[Introduction](introduction.md)

# Part 1: Using morrow-glow

- [Tutorial: from the first start to a saved chart](guide/tutorial.md)
- [The screens](guide/screens.md)
  - [Overview](guide/overview.md)
  - [Catalog and Lineage](guide/catalog-lineage.md)
  - [Reading the dbt docs](guide/dbt-docs.md)
  - [Model editor](guide/model-editor.md)
  - [Pipelines](guide/pipelines.md)
  - [Metrics](guide/metrics.md)
  - [Agent audit and Ontology](guide/agent-ontology.md)
- [Command line reference](guide/cli.md)
- [Backup and restore](guide/backup.md)

# Part 2: Data engineering basics

- [The big picture](learn/overview.md)
- [1. Loading: dlt](learn/ingestion.md)
- [2. Storage: RustFS, Iceberg and Polaris](learn/storage.md)
- [3. Query engine: DuckDB](learn/duckdb.md)
- [4. Transformation: dbt](learn/transformation.md)
- [5. Data modelling](learn/modeling.md)
- [6. Data quality: dbt tests](learn/quality.md)
- [7. Orchestration: Dagster](learn/orchestration.md)
- [8. Lineage](learn/lineage.md)
- [9. Semantic layer: MetricFlow](learn/semantic-layer.md)
- [10. Visualization](learn/visualization.md)
- [11. Ontologies and AI agents](learn/ontology-agents.md)
- [12. Building the platform: Docker Compose](learn/platform.md)
- [13. Operating the platform: Kubernetes (planned for v2.0.0)]()

# Part 3: Inside the code

- [How to read this part](implement/overview.md)
  - [Loading](implement/ingestion.md)
  - [Transformation and tests](implement/dbt.md)
  - [Pipelines](implement/dagster.md)
  - [Services](implement/compose.md)
