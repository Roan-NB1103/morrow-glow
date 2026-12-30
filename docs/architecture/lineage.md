# Data pipeline lineage

> The demo's data from the generator to Gold and the ontology, at table level and at column level. Table level is what the Lineage screen shows (from the dbt manifest). **Column level is written by hand from the dbt SQL** (each table names its model file); the product does not compute it yet (spike #47 chose the approach). When a model changes, update this page in the same change.

## Layers

| Layer | Where | Written by | Format | Key decisions |
|---|---|---|---|---|
| Landing | `data/local/landing/<date>/` | `demo/generator/generate.py` | CSV/JSON files + `manifest.json` with SHA-256 | D005 (synthetic, CC0-1.0) |
| Bronze | Iceberg namespace `bronze`, catalog `playground` | `demo/ingestion/ingest.py` (dlt, writer principal) | append-only, one row per landed row with provenance and change columns | ADR-0006, ADR-0015, ADR-0016 |
| Silver | Iceberg namespace `silver` | dbt models `demo/dbt/models/silver/` | current state per key (soft deletes), change history for customers and products | ADR-0013, ADR-0016 |
| Gold | Iceberg namespace `gold` | dbt models `demo/dbt/models/gold/` | star schema: dimensions (one SCD2) and facts | ADR-0016 (AUTO CDC SCD2 rules) |
| Ontology | `demo/ontology/retail.ttl` | hand-written | RDF/OWL; `mg:table` and column annotations map classes and properties to Gold | ADR-0003 |

## Table level

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#dbe8f7", "primaryBorderColor": "#2f5f98", "primaryTextColor": "#0f2440", "lineColor": "#4a6a92", "clusterBkg": "#f5f8fc", "clusterBorder": "#b7cbe3", "actorBkg": "#dbe8f7", "actorBorder": "#2f5f98", "actorTextColor": "#0f2440", "actorLineColor": "#9fb9da", "signalColor": "#2f4f78", "signalTextColor": "#0f2440", "noteBkgColor": "#eef4fb", "noteBorderColor": "#9fb9da", "noteTextColor": "#0f2440", "activationBkgColor": "#c4d9f1", "labelBoxBkgColor": "#dbe8f7", "labelBoxBorderColor": "#2f5f98", "loopTextColor": "#0f2440", "edgeLabelBackground": "#ffffff"}, "sequence": {"wrap": true, "width": 120, "actorMargin": 24, "noteMargin": 8}}}%%
flowchart LR
  classDef landing fill:#f5f8fc,stroke:#9fb9da,color:#0f2440
  classDef bronze fill:#dbe8f7,stroke:#6f95c4,color:#0f2440
  classDef silver fill:#9cc0e8,stroke:#2f6db5,color:#0f2440
  classDef gold fill:#2f6db5,stroke:#1d4a80,color:#ffffff
  classDef onto fill:#e6dcf5,stroke:#6b4fa0,color:#222

  subgraph L[Landing]
    l_st[stores]:::landing
    l_pr[products]:::landing
    l_cu[customers]:::landing
    l_or[orders]:::landing
    l_oi[order_items]:::landing
    l_pa[payments]:::landing
    l_re[returns]:::landing
  end
  subgraph B[Bronze]
    b_st[raw_stores]:::bronze
    b_pr[raw_products]:::bronze
    b_cu[raw_customers]:::bronze
    b_or[raw_orders]:::bronze
    b_oi[raw_order_items]:::bronze
    b_pa[raw_payments]:::bronze
    b_re[raw_returns]:::bronze
    b_mc[mg_load_commits]:::bronze
  end
  subgraph S[Silver]
    s_st[stores]:::silver
    s_pr[products]:::silver
    s_pv[product_versions]:::silver
    s_cu[customers]:::silver
    s_cv[customer_versions]:::silver
    s_or[orders]:::silver
    s_oi[order_items]:::silver
    s_pa[payments]:::silver
    s_re[returns]:::silver
  end
  subgraph G[Gold]
    g_ds[dim_store]:::gold
    g_dp[dim_product]:::gold
    g_dc[dim_customer_scd2]:::gold
    g_dd[dim_date]:::gold
    g_fo[fct_order_items]:::gold
    g_fp[fct_payments]:::gold
  end

  l_st --> b_st --> s_st --> g_ds
  l_pr --> b_pr --> s_pr --> g_dp
  b_pr --> s_pv
  l_cu --> b_cu --> s_cu
  b_cu --> s_cv --> g_dc
  l_or --> b_or --> s_or
  l_oi --> b_oi --> s_oi
  l_pa --> b_pa --> s_pa
  l_re --> b_re --> s_re

  s_oi --> g_fo
  s_or --> g_fo
  s_st --> g_fo
  g_dc --> g_fo
  s_re --> g_fo
  s_pa --> g_fp
  s_or --> g_fp
  s_st --> g_fp
  s_or --> g_dd
  s_pa --> g_dd
  s_st --> g_dd
```

`mg_load_commits` (no arrows drawn: every Silver model reads it) holds one record per dlt load and Bronze table (commit time, snapshot); Silver uses it for the committed time of each change (`_mg_committed_at`) and the as-of reads (ADR-0015, ADR-0016). One Dagster run of `retail_daily` builds all of it: the asset `bronze_ingestion` (all Bronze tables), then the dbt assets in dependency order, with every dbt test as an asset check.

### Ontology to Gold

| Class (label) | Gold table | Mapped properties (column) |
|---|---|---|
| Customer | `gold.dim_customer_scd2` | — |
| Customer version | `gold.dim_customer_scd2` | segment (`segment`) |
| Store (Online store, Physical store) | `gold.dim_store` | time zone (`timezone`) |
| Product | `gold.dim_product` | category (`category`) |
| Order line | `gold.fct_order_items` | line amount (`line_amount`), refund amount (`refund_amount`), order status (`order_status`); relations to Order, Product, Customer version, Calendar day |
| Payment | `gold.fct_payments` | relation to Order |
| Calendar day | `gold.dim_date` | — |
| Party, Order, Refund | — (no table of their own) | Order is reached through `fct_order_items.order_id` |

The Ontology screen checks each mapping against the newest dbt run and flags a table or column that does not exist.

## Column level

Columns added in every Bronze table by `ingest.py`: `_dlt_load_id`, `_mg_batch_date`, `_mg_source_file`, `_mg_source_line`, `_mg_source_sha256` (provenance) and, with CDC, `_mg_op`, `_mg_seq`, `_mg_capture` (change events). Silver passes the provenance columns through (`provenance_columns()` in `macros/silver.sql`) and adds `_mg_committed_at` from `mg_load_commits` (`tracking_columns()`).

Notation: `cast` = type conversion only; `join` = taken from a joined table; `derived` = computed.

### `gold.fct_order_items` — `models/gold/fct_order_items.sql`, grain: one order line

| Column | From | Rule |
|---|---|---|
| `order_item_id`, `order_id`, `line_number`, `product_id`, `quantity` | `silver.order_items` ← `bronze.raw_order_items` | passed through |
| `unit_price`, `line_amount` | `silver.order_items` ← `raw_order_items.unit_price`, `.line_amount` | `cast` decimal(18,2) in Silver |
| `customer_id`, `store_id`, `currency` | `silver.orders` ← `raw_orders` | `join` on `order_id` |
| `ordered_at` | `silver.orders.ordered_at` ← `raw_orders.ordered_at` | `cast` timestamptz in Silver |
| `order_status` | `silver.orders.status` | `join`, renamed |
| `order_updated_at` | `silver.orders.updated_at` | `join`, renamed |
| `order_date_local` | `silver.orders.ordered_at`, `silver.stores.timezone` | `derived`: `local_date()` macro, the order time in the store's time zone |
| `customer_version_id` | `gold.dim_customer_scd2` | `join`: the customer's version valid at `ordered_at` (`valid_from <= ordered_at < valid_to`) |
| `returned_quantity` | `silver.returns.quantity` ← `raw_returns` | `derived`: sum per `order_item_id`, 0 when none |
| `refund_amount` | `silver.returns.refund_amount` ← `raw_returns` | `derived`: sum per `order_item_id`, 0 when none, decimal(18,2) |
| `payment_completed_at` | `silver.payments` (`paid_at`, `amount`, `payment_type`, `currency`), `silver.returns` (`returned_at`, `refund_amount`), `silver.orders.order_total` | `derived`: the first moment at which payments less refunds are above zero and cover the total less what was returned; empty when there is none (ADR-0025) |
| `payment_completed_date_local` | `payment_completed_at`, `silver.stores.timezone` | `derived`: `local_date()` macro |

### `gold.fct_payments` — `models/gold/fct_payments.sql`, grain: one payment or refund

| Column | From | Rule |
|---|---|---|
| `payment_id`, `order_id`, `payment_type`, `method`, `currency` | `silver.payments` ← `raw_payments` | passed through |
| `amount` | `silver.payments.amount` | `cast` decimal(18,2) in Silver |
| `paid_at` | `silver.payments.paid_at` | `cast` timestamptz in Silver |
| `customer_id`, `store_id` | `silver.orders` | `join` on `order_id` |
| `signed_amount` | `amount`, `payment_type` | `derived`: negative for `refund` |
| `paid_date_local` | `paid_at`, `silver.stores.timezone` | `derived`: `local_date()` |

### `gold.dim_customer_scd2` — `models/gold/dim_customer_scd2.sql`, grain: one customer version

| Column | From | Rule |
|---|---|---|
| `customer_version_id` | `silver.customer_versions` | `version_key()` over `customer_id`, `segment`, `city`, `signup_date`, `created_at` |
| `customer_id`, `segment`, `city`, `signup_date` | `silver.customer_versions` ← `raw_customers` | passed through (`signup_date` cast to date in Silver) |
| `version_number` | — | `derived`: row number per customer in change order |
| `valid_from` | `silver.customer_versions.updated_at` | `derived`: time the version opened |
| `valid_to` | next opening change's `updated_at` | `derived`: null for the current version |
| `is_current` | `valid_to` | `derived`: `valid_to is null` |

A new version opens when `segment`, `city` or `signup_date` change, on the first record, or after a delete; change order is `updated_at`, then `_mg_seq`, `_dlt_load_id`, source file and line (ADR-0016, AUTO CDC SCD2 rules).

### `gold.dim_product` — `models/gold/dim_product.sql`, grain: one product (current state)

| Column | From | Rule |
|---|---|---|
| `product_id`, `product_name`, `category`, `currency`, `updated_at`, `is_deleted`, `deleted_at` | `silver.products` ← `raw_products` | passed through (soft delete kept) |
| `current_unit_price` | `silver.products.unit_price` | renamed |

### `gold.dim_store` — `models/gold/dim_store.sql`, grain: one store

| Column | From | Rule |
|---|---|---|
| `store_id`, `store_name`, `store_type`, `timezone`, `opened_on`, `updated_at` | `silver.stores` ← `raw_stores` | passed through (`opened_on` cast to date in Silver) |

### `gold.dim_date` — `models/gold/dim_date.sql`, grain: one calendar day

| Column | From | Rule |
|---|---|---|
| `date_day` | local order and payment dates (`silver.orders`, `silver.payments`, `silver.stores.timezone`) | `derived`: every day from the first to the last local date |
| `year`, `quarter`, `month`, `month_name`, `day_of_month`, `iso_day_of_week`, `day_name`, `iso_year`, `iso_week`, `is_weekend` | `date_day` | `derived`: calendar functions |

### Silver from Bronze

Every Silver model reads one Bronze table and casts its columns; the current-state models keep the newest change per key (`current_state()`), the `*_versions` models keep every distinct version (`latest_per_key()`). Casts: amounts and prices to decimal(18,2), times to timestamptz, dates to date. Silver models and their Bronze sources: `stores` ← `raw_stores`, `products` and `product_versions` ← `raw_products`, `customers` and `customer_versions` ← `raw_customers`, `orders` ← `raw_orders`, `order_items` ← `raw_order_items`, `payments` ← `raw_payments`, `returns` ← `raw_returns`.
