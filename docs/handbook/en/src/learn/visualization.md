# 10. Visualization

## Purpose

A chart lets people see trends and differences at a glance.

## Place in the whole

The Metrics screen draws aggregated metrics; the Model editor draws the result of your SQL.

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  G[(gold)] --> MF[Metric] --> C1[Chart in Metrics]:::focus
  T[(Any layer)] --> SQL[SQL] --> C2[Chart in Model editor]:::focus
```

## Basics

Choose a chart by what you want to say.

| You want to show | Use |
|---|---|
| Change over time | A line chart |
| A comparison of items | A bar chart |
| A ranking | A ranking (horizontal bars) |
| Exact numbers | A table |

To avoid misunderstandings, check that

- the unit and the period are stated,
- the axis of a bar chart starts at 0,
- periods that are not complete yet look different from finished ones, and
- there are not too many series.

If you put this month's sales so far beside last month's, for example, it looks as if sales had fallen.

## Use in morrow-glow

- Periods without complete data look different in charts.
- You can save single charts. Dashboards with several charts are planned for v0.2.0.

## Try it

- **Where:** the [Metrics](../guide/metrics.md) screen of morrow-glow
- **Data:** morrow-glow's demo data
- **Changes:** none (you only look)

Open **Total revenue** and set **Group by** to **Store**. Switch between the line chart and the ranking, and see what each one tells you.

## Official documentation

morrow-glow draws charts in its own web UI, not in an external BI tool. [Metrics](../guide/metrics.md) explains how to use it.
