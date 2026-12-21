-- One row per returned order line.
-- Built like every current-state model (README.md, "Silver" and "Capture
-- modes"): each run recomputes, from the whole Bronze history, every return
-- with a change in a load this run reads, by the rules of its capture mode
-- (macros/silver.sql, current_state). As a timestamp source, the row with the
-- latest updated_at; as a change log, the latest change, with deletes kept as
-- soft deletes (is_deleted, deleted_at).
{{ config(unique_key='return_id') }}

with {{ touched_history('raw_returns', 'return_id') }},

typed as (
    select
        return_id,
        order_item_id,
        order_id,
        quantity,
        reason,
        cast(refund_amount as decimal(18, 2)) as refund_amount,
        cast(returned_at as timestamptz) as returned_at,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        {{ tracking_columns() }}
    from history
),

{{ current_state('return_id', ['return_id', 'order_item_id', 'order_id', 'quantity', 'reason', 'refund_amount', 'returned_at'], 'typed') }}
