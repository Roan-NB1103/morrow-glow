# The big picture

## Purpose

Data from business systems is not ready for analysis. Each system has its own format, and records are changed and deleted. A data platform collects this data, cleans it and offers it in a form that means the same to everyone.

The modern data stack builds such a platform from several tools, each with its own job.

## Steps and tools

| Step | Job | Tool in morrow-glow |
|---|---|---|
| [Loading](ingestion.md) | Collect data from outside | dlt |
| [Storage](storage.md) | Manage files as tables | RustFS, Apache Iceberg, Apache Polaris |
| [Query engine](duckdb.md) | Run SQL | DuckDB |
| [Transformation](transformation.md) and [modelling](modeling.md) | Shape data for analysis | dbt |
| [Data quality](quality.md) | Find errors in data | dbt tests |
| [Orchestration](orchestration.md) | Run the work in the right order | Dagster |
| [Lineage](lineage.md) | Trace where data comes from and where it goes | dbt metadata |
| [Semantic layer](semantic-layer.md) | Define metrics in one place | MetricFlow |
| [Visualization](visualization.md) | Share results as charts | Web UI |

The [architecture](../introduction.md#architecture) shows how the tools connect.

## ETL and ELT

Transforming data before storing it is called ETL; storing it first and transforming it later is called ELT. morrow-glow uses ELT. Because the data is kept as it arrived, you can change a transformation and run it again from the original.

## The medallion architecture

Tables are divided into three layers by quality.

| Layer | Content | Mostly used by |
|---|---|---|
| bronze | Data as it was loaded | Data engineers |
| silver | Cleaned data: no duplicates, proper types | Data engineers, analysts |
| gold | Data shaped for aggregation and analysis | Analysts, business users |

Layers make it easier to find the step where a problem began, and you write each cleaning step only once.

## Official documentation

- [Medallion architecture (Azure Databricks)](https://learn.microsoft.com/azure/databricks/lakehouse/medallion)
- [Introduction (dbt)](https://docs.getdbt.com/docs/introduction)
