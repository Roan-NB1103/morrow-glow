-- One row per payment event: a payment at checkout, or a refund after a
-- cancellation or a return. Events do not change; this removes duplicates.
{{ config(unique_key='payment_id') }}

with bronze as (
    {{ bronze_rows('raw_payments') }}
),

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
        {{ provenance_columns() }}
    from bronze
),

{{ latest_per_key('payment_id', 'typed') }}
