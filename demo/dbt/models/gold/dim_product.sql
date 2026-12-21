-- Grain: one row per product, current attributes (SCD Type 1). A deleted
-- product keeps its row, marked by is_deleted (soft delete, as Fivetran's
-- _fivetran_deleted; ADR-0016). The price at order time is on the order lines
-- (fct_order_items.unit_price), so the current list price here is for
-- reference only.
{{ config(unique_key='product_id') }}

select
    product_id,
    product_name,
    category,
    unit_price as current_unit_price,
    currency,
    updated_at,
    is_deleted,
    deleted_at
from {{ ref('products') }}
