# 8. Lineage

## Purpose

Lineage shows where data comes from and where it is used. There are two main uses.

- **Impact analysis:** what a change to a table would affect (following it downstream)
- **Root cause analysis:** where a wrong number began (following it upstream)

## Place in the whole

dbt writes metadata on each run. The Control Plane reads it and shows it on the screen.

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  M[dbt models<br/>with ref] --> J[manifest.json<br/>dependencies]:::focus
  J --> CP[Control Plane] --> L[Lineage screen]:::focus
  M --> DG[dbt docs generate] --> DD[dbt docs]:::focus
```

## Basics

| Kind | What it follows |
|---|---|
| Table lineage | Dependencies between tables |
| Column lineage | Dependencies between columns |
| Run lineage | Which run read and wrote which data, and when |

Lineage written by hand soon differs from reality. Taking it from the SQL and the run records is more reliable.

## Use in morrow-glow

- Dependencies between tables come from dbt's metadata. Because models use `ref()`, nothing else has to be recorded.
- Your own models are included automatically.

Two screens show lineage.

| Screen | What it is good for |
|---|---|
| [Lineage](../guide/catalog-lineage.md#lineage) | Everything from bronze to gold in one diagram |
| [dbt docs](../guide/dbt-docs.md) | In a new tab: one model at a time, as many steps up and down as you choose, with its SQL, columns and tests |

Column lineage is not shown. dbt needs to analyse the SQL for it, and the open source distribution in use (dbt-oss 2.0.15) does not include that analysis.

This is the lineage of the standard tables. Two facts, order lines and payments, are at its centre.

```mermaid
flowchart LR
  subgraph bronze
    b1[raw_stores]
    b2[raw_products]
    b3[raw_customers]
    b4[raw_orders]
    b5[raw_order_items]
    b6[raw_payments]
    b7[raw_returns]
  end
  subgraph silver
    s1[stores]
    s2[products]
    s3[customer_versions]
    s4[orders]
    s5[order_items]
    s6[payments]
    s7[returns]
  end
  subgraph gold
    g1[dim_store]
    g2[dim_product]
    g3[dim_customer_scd2]
    g4[fct_order_items]
    g5[fct_payments]
    g6[dim_date]
  end
  b1 --> s1 --> g1
  b2 --> s2 --> g2
  b3 --> s3 --> g3 --> g4
  b4 --> s4 --> g4
  b5 --> s5 --> g4
  b6 --> s6 --> g5
  b7 --> s7 --> g4
  s1 --> g4
  s6 --> g4
  s4 --> g5
  s1 --> g5
  s1 --> g6
  s4 --> g6
  s6 --> g6
```

The diagram leaves out `silver.customers` and `silver.product_versions`.

## Try it

- **Where:** the [Lineage](../guide/catalog-lineage.md) screen of morrow-glow
- **Data:** morrow-glow's demo data
- **Changes:** none (you only look)

Select `gold.fct_order_items` and follow it upstream to bronze. Then select `silver.orders` and see which tables a change would affect.

Open the same `fct_order_items` in the [dbt docs](../guide/dbt-docs.md#try-it) to see, in its SQL, the `ref()` that each dependency comes from.

## Official documentation

- [View documentation](https://docs.getdbt.com/docs/build/view-documentation)
- [Column-level lineage](https://docs.getdbt.com/docs/explore/column-level-lineage)
- [ref](https://docs.getdbt.com/reference/dbt-jinja-functions/ref)
