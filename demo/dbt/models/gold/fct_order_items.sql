-- Grain: one row per order line. Each line carries its order's latest status,
-- the store's local order date (key to dim_date), the customer version valid
-- when the order was placed (key to dim_customer_scd2), the price at order
-- time and what was returned of it. Recomputed in full on every run and
-- merged on the line key: an order's status changes, a late-arriving order,
-- or a customer version that arrives later all update the lines they touch.
{{ config(unique_key='order_item_id') }}

with returned as (
    select
        order_item_id,
        sum(quantity) as returned_quantity,
        sum(refund_amount) as refund_amount
    from {{ ref('returns') }}
    group by order_item_id
)

select
    i.order_item_id,
    i.order_id,
    i.line_number,
    i.product_id,
    o.customer_id,
    c.customer_version_id,
    o.store_id,
    o.ordered_at,
    {{ local_date('o.ordered_at', 's.timezone') }} as order_date_local,
    o.status as order_status,
    i.quantity,
    i.unit_price,
    i.line_amount,
    cast(coalesce(r.returned_quantity, 0) as bigint) as returned_quantity,
    cast(coalesce(r.refund_amount, 0) as decimal(18, 2)) as refund_amount,
    o.currency,
    o.updated_at as order_updated_at
from {{ ref('order_items') }} as i
left join {{ ref('orders') }} as o on i.order_id = o.order_id
left join {{ ref('stores') }} as s on o.store_id = s.store_id
left join {{ ref('dim_customer_scd2') }} as c
    on o.customer_id = c.customer_id
    and o.ordered_at >= c.valid_from
    and (c.valid_to is null or o.ordered_at < c.valid_to)
left join returned as r on i.order_item_id = r.order_item_id
