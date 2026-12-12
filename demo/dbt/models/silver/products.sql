-- One row per product, its latest version (the current list price). Order
-- lines carry the price at order time, so revenue never reads this price.
{{ config(unique_key='product_id') }}

with bronze as (
    {{ bronze_rows('raw_products') }}
),

typed as (
    select
        product_id,
        product_name,
        category,
        cast(unit_price as decimal(18, 2)) as unit_price,
        currency,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }}
    from bronze
),

{{ latest_per_key('product_id', 'typed') }}
