-- One row per order line, with the unit price at order time. Lines do not
-- change; this removes the duplicate rows of Bronze.
{{ config(unique_key='order_item_id') }}

with bronze as (
    {{ bronze_rows('raw_order_items') }}
),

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
        {{ provenance_columns() }}
    from bronze
),

{{ latest_per_key('order_item_id', 'typed') }}
