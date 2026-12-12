-- Grain: one row per product, current attributes (SCD Type 1). The price at
-- order time is on the order lines (fct_order_items.unit_price), so the
-- current list price here is for reference only.
{{ config(unique_key='product_id') }}

select
    product_id,
    product_name,
    category,
    unit_price as current_unit_price,
    currency,
    updated_at
from {{ ref('products') }}
