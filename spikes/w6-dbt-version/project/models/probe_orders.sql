-- Synthetic rows only (no real data).
{{ config(materialized='table', catalog_name='lake') }}
select * from (values
    (1, date '2026-04-01', 'store_a', 12.50),
    (2, date '2026-04-01', 'store_b', 7.25),
    (3, date '2026-04-02', 'store_a', 30.00)
) as t(order_id, order_date, store_id, amount)
