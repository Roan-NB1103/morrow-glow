-- One row per payment event (a payment at checkout, or a refund after a
-- cancellation or a return).
-- Built like every current-state model (README.md, "Silver" and "Capture
-- modes"): each run recomputes, from the whole Bronze history, every payment event
-- with a change in a load this run reads, by the rules of its capture mode
-- (macros/silver.sql, current_state). As a timestamp source, the row with the
-- latest updated_at; as a change log, the latest change, with deletes kept as
-- soft deletes (is_deleted, deleted_at).
{{ config(unique_key='payment_id') }}

with {{ touched_history('raw_payments', 'payment_id') }},

typed as (
    select
        payment_id,
        order_id,
        payment_type,
        method,
        cast(amount as decimal(18, 2)) as amount,
        currency,
        cast(paid_at as timestamptz) as paid_at,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        {{ tracking_columns() }}
    from history
),

{{ current_state('payment_id', ['payment_id', 'order_id', 'payment_type', 'method', 'amount', 'currency', 'paid_at'], 'typed') }}
