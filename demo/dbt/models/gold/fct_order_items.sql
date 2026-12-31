-- Grain: one row per order line. Each line carries its order's latest status,
-- the store's local order date (key to dim_date), the customer version valid
-- when the order was placed (key to dim_customer_scd2), the price at order
-- time, what was returned of it and when the order was paid in full
-- (ADR-0025, decision 3). Recomputed in full on every run and
-- merged on the line key: an order's status changes, a late-arriving order,
-- or a customer version that arrives later all update the lines they touch.
{{ config(unique_key='order_item_id') }}

with returned as (
    select
        order_item_id,
        sum(quantity) as returned_quantity,
        sum(refund_amount) as refund_amount
    from {{ ref('returns') }}
    where not is_deleted
    group by order_item_id
),

-- What was paid of each order, and what a return took off its price, by moment.
-- Only money in the order's currency counts.
money as (
    select
        p.order_id,
        p.paid_at as happened_at,
        case when p.payment_type = 'refund' then -p.amount else p.amount end as paid,
        0 as credited
    from {{ ref('payments') }} as p
    inner join {{ ref('orders') }} as o on p.order_id = o.order_id and p.currency = o.currency
    where not p.is_deleted
    union all
    select order_id, returned_at, 0, refund_amount
    from {{ ref('returns') }}
    where not is_deleted
),

-- Events of one moment are taken together, so their order does not matter.
moments as (
    select order_id, happened_at, sum(paid) as paid, sum(credited) as credited
    from money
    group by order_id, happened_at
),

balances as (
    select
        order_id,
        happened_at,
        sum(paid) over so_far as paid,
        sum(credited) over so_far as credited
    from moments
    window so_far as (partition by order_id order by happened_at rows unbounded preceding)
),

-- The first moment at which the payments cover what is still owed. A later
-- refund does not undo it.
settled as (
    select b.order_id, min(b.happened_at) as payment_completed_at
    from balances as b
    inner join {{ ref('orders') }} as o on b.order_id = o.order_id
    where b.paid > 0 and b.paid >= o.order_total - b.credited
    group by b.order_id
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
    o.updated_at as order_updated_at,
    p.payment_completed_at,
    {{ local_date('p.payment_completed_at', 's.timezone') }} as payment_completed_date_local
from {{ ref('order_items') }} as i
left join {{ ref('orders') }} as o on i.order_id = o.order_id
left join {{ ref('stores') }} as s on o.store_id = s.store_id
left join {{ ref('dim_customer_scd2') }} as c
    on o.customer_id = c.customer_id
    and o.ordered_at >= c.valid_from
    and (c.valid_to is null or o.ordered_at < c.valid_to)
left join returned as r on i.order_item_id = r.order_item_id
left join settled as p on i.order_id = p.order_id
