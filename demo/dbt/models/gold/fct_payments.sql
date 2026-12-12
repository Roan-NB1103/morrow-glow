-- Grain: one row per payment event: a payment at checkout, or a refund on
-- cancellation or return. signed_amount is positive for payments and negative
-- for refunds, so its sum is the net amount received. Dates are in the order's
-- store time zone. Recomputed in full on every run and merged on the key.
{{ config(unique_key='payment_id') }}

select
    p.payment_id,
    p.order_id,
    o.customer_id,
    o.store_id,
    p.payment_type,
    p.method,
    p.amount,
    case when p.payment_type = 'refund' then -p.amount else p.amount end as signed_amount,
    p.currency,
    p.paid_at,
    {{ local_date('p.paid_at', 's.timezone') }} as paid_date_local
from {{ ref('payments') }} as p
left join {{ ref('orders') }} as o on p.order_id = o.order_id
left join {{ ref('stores') }} as s on o.store_id = s.store_id
