# 5. Data modelling

## Purpose

Modelling designs tables that are easy to analyse and hard to misuse. Even correct SQL gives wrong numbers if the table behind it is badly designed.

## Place in the whole

Silver puts the business data in order, and gold shapes it for analysis. The diagram shows how `gold.fct_order_items`, the table behind the sales metrics, is made.

```mermaid
flowchart LR
  classDef focus fill:#ffe9a8,stroke:#b8860b,color:#222,stroke-width:2px
  OI[silver.order_items] --> F[gold.fct_order_items<br/>fact]:::focus
  O[silver.orders] --> F
  R[silver.returns] --> F
  P[silver.payments] --> F
  ST[silver.stores] --> F
  CV[silver.customer_versions] --> C[gold.dim_customer_scd2<br/>dimension]:::focus
  C --> F
  ST --> DS[gold.dim_store<br/>dimension]:::focus
  PR[silver.products] --> DP[gold.dim_product<br/>dimension]:::focus
```

## Basics

### Grain

The **grain** is what one row stands for. Decide it first when you design a table.

| Table | Grain |
|---|---|
| `bronze.raw_orders` | One row per change of an order |
| `silver.orders` | One row per order |
| `gold.fct_order_items` | One row per order line |

If you aggregate without checking the grain, you may count the same order many times.

### Facts and dimensions

| Kind | Content | Examples |
|---|---|---|
| Fact | Events and numbers | Order lines, payments |
| Dimension | What you analyse by | Store, product, customer, date |

A design with a fact in the centre and dimensions around it is called a **star schema**.

### Keeping history (SCD)

Some attributes change over time, such as where a customer lives. There are two common ways to handle them.

| Way | What it does | Character |
|---|---|---|
| SCD type 1 | Overwrites with the latest value | Simple, but the past is lost |
| SCD type 2 | Adds a row for each change, with the period it was valid | You can aggregate by "where the customer lived when they bought it" |

## Use in morrow-glow

- `gold.dim_customer_scd2` is an SCD type 2 table. A row is valid from `valid_from` (included) to `valid_to` (not included).
- Changes that arrive late are put in the right place in the history, by the time they happened.

Making tables with history on the screen is planned for v0.2.0.

## Try it

- **Where:** the [Model editor](../guide/model-editor.md) of morrow-glow
- **Data:** morrow-glow's demo data (after the first pipeline run)
- **Changes:** none (it only reads)

Compare the results of these two queries.

```sql
select count(*) as row_count, count(distinct order_id) as orders
from bronze.raw_orders
```

```sql
select count(*) as row_count, count(distinct order_id) as orders
from silver.orders
```

Bronze has more rows than orders; in silver the two numbers are the same.

## The code

[Transformation and tests](../implement/dbt.md)

## Official documentation

- [How we structure our dbt projects](https://docs.getdbt.com/best-practices/how-we-structure/1-guide-overview)
- [Marts: Business-defined entities](https://docs.getdbt.com/best-practices/how-we-structure/4-marts)
- [Snapshots](https://docs.getdbt.com/docs/build/snapshots) (dbt's own way to keep history; morrow-glow does not use it)
