-- One row per returned order line.
{{ config(unique_key='return_id') }}

with bronze as (
    {{ bronze_rows('raw_returns') }}
),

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
        {{ provenance_columns() }}
    from bronze
),

{{ latest_per_key('return_id', 'typed') }}
