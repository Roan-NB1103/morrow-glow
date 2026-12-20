-- One row per product, its current state (the current list price; README.md,
-- "Silver"; ADR-0016). Built like customers: recomputed from the whole Bronze
-- history of every product with a new change; a deleted product keeps its last
-- known attributes with is_deleted and deleted_at. Order lines carry the price
-- at order time, so revenue never reads this price.
{{ config(unique_key='product_id') }}

with recorded as (
    {{ recorded_rows('raw_products') }}
),

history as (
    select * from recorded
    {%- if is_incremental() %}
    where product_id in (select product_id from recorded where {{ since_watermark() }})
    {%- endif %}
),

typed as (
    select
        product_id,
        product_name,
        category,
        cast(unit_price as decimal(18, 2)) as unit_price,
        currency,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        _mg_op,
        _mg_seq,
        _mg_committed_at
    from history
),

{{ current_state('product_id', ['product_id', 'product_name', 'category', 'unit_price', 'currency'], 'typed') }}
