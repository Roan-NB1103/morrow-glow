-- One row per product in its current state: the current list price (README.md,
-- "Silver"; ADR-0016). Order lines carry the price at order time, so revenue
-- never reads this price. A deleted product keeps its last known attributes.
-- Built like every current-state model (README.md, "Silver" and "Capture
-- modes"): each run recomputes, from the whole Bronze history, every product
-- with a change in a load this run reads, by the rules of its capture mode
-- (macros/silver.sql, current_state). As a timestamp source, the row with the
-- latest updated_at; as a change log, the latest change, with deletes kept as
-- soft deletes (is_deleted, deleted_at).
{{ config(unique_key='product_id') }}

with {{ touched_history('raw_products', 'product_id') }},

typed as (
    select
        product_id,
        product_name,
        category,
        cast(unit_price as decimal(18, 2)) as unit_price,
        currency,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        {{ tracking_columns() }}
    from history
),

{{ current_state('product_id', ['product_id', 'product_name', 'category', 'unit_price', 'currency'], 'typed') }}
