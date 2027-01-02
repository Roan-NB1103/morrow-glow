# 9. Semantic layer: MetricFlow

## Purpose

If every department defines "revenue" in its own way, the numbers never match and discussions go in circles. A semantic layer keeps the definition of each metric in one place, so that everyone gets the same answer.

## Place in the whole

MetricFlow only writes SQL; DuckDB does the computing.

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  U[Metrics screen<br/>metric, period, group] --> MF[MetricFlow<br/>writes the SQL]:::focus
  DEF[Metric definitions]:::focus --> MF
  MF --> DK[DuckDB] --> R[Result]
  G[(gold)] --> DK
```

## Basics

| Term | Meaning | Example |
|---|---|---|
| Metric | A number with a defined calculation | Total revenue |
| Dimension | What you split a metric by | Store, product category |
| Entity | A key that joins tables | Store ID |
| Time dimension | The date that counts | The day the order was fully paid |

From these definitions MetricFlow writes SQL with the joins and aggregations it needs.

### What a definition has to settle

For revenue, decide at least

- which date counts (ordered, paid or shipped),
- how to treat cancellations and returns, and
- which orders are included.

### Averages and ratios

You cannot add up averages or ratios later. The average of each store's average price is not the average price overall. Aggregate the numerator and the denominator separately, and divide at the end.

## Use in morrow-glow

- The standard revenue metrics count on the day an order is fully paid and leave out cancelled orders. Returns are subtracted from the day of the original sale.
- You can define metrics on the screen. Averages and ratios are still in development and will be reviewed in v0.2.0.

## Try it

- **Where:** the [Metrics](../guide/metrics.md) screen of morrow-glow
- **Data:** morrow-glow's demo data
- **Changes:** none (you only look)

Show **Average order value** by store, and compare the plain average of the stores with the overall value. They usually differ, because the stores have different numbers of orders.

## The code

[Transformation and tests](../implement/dbt.md)

## Official documentation

Version in use: MetricFlow 0.214.0

- [About MetricFlow](https://docs.getdbt.com/docs/build/about-metricflow)
- [Semantic models](https://docs.getdbt.com/docs/build/semantic-models)
- [Metrics overview](https://docs.getdbt.com/docs/build/metrics-overview)
