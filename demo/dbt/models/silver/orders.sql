-- One row per order, its latest status: placed, then shipped and delivered,
-- or cancelled. Late-arriving orders keep their original updated_at and still
-- arrive with a later load, which bronze_rows reads.
{{ config(unique_key='order_id') }}

with bronze as (
    {{ bronze_rows('raw_orders') }}
),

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
        {{ provenance_columns() }}
    from bronze
),

{{ latest_per_key('order_id', 'typed') }}
