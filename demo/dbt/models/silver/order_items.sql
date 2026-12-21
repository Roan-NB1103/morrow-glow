-- One row per order line, with the unit price at order time. Lines do not
-- change at the source; this removes the duplicate rows of Bronze.
-- Built like every current-state model (README.md, "Silver" and "Capture
-- modes"): each run recomputes, from the whole Bronze history, every order line
-- with a change in a load this run reads, by the rules of its capture mode
-- (macros/silver.sql, current_state). As a timestamp source, the row with the
-- latest updated_at; as a change log, the latest change, with deletes kept as
-- soft deletes (is_deleted, deleted_at).
{{ config(unique_key='order_item_id') }}

with {{ touched_history('raw_order_items', 'order_item_id') }},

typed as (
    select
        order_item_id,
        order_id,
        line_number,
        product_id,
        quantity,
        cast(unit_price as decimal(18, 2)) as unit_price,
        cast(line_amount as decimal(18, 2)) as line_amount,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        {{ tracking_columns() }}
    from history
),

{{ current_state('order_item_id', ['order_item_id', 'order_id', 'line_number', 'product_id', 'quantity', 'unit_price', 'line_amount'], 'typed') }}
