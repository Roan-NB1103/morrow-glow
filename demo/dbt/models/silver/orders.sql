-- One row per order in its current state: its latest status (placed, then
-- shipped and delivered, or cancelled). Late-arriving orders keep their
-- original updated_at and still arrive with a later load, which touched_history
-- reads.
-- Built like every current-state model (README.md, "Silver" and "Capture
-- modes"): each run recomputes, from the whole Bronze history, every order
-- with a change in a load this run reads, by the rules of its capture mode
-- (macros/silver.sql, current_state). As a timestamp source, the row with the
-- latest updated_at; as a change log, the latest change, with deletes kept as
-- soft deletes (is_deleted, deleted_at).
{{ config(unique_key='order_id') }}

with {{ touched_history('raw_orders', 'order_id') }},

typed as (
    select
        order_id,
        customer_id,
        store_id,
        cast(ordered_at as timestamptz) as ordered_at,
        status,
        cast(order_total as decimal(18, 2)) as order_total,
        currency,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        {{ tracking_columns() }}
    from history
),

{{ current_state('order_id', ['order_id', 'customer_id', 'store_id', 'ordered_at', 'status', 'order_total', 'currency'], 'typed') }}
