-- Golden query of the revenue metrics (demo/dbt/README.md, "Metric golden query").
--
-- Plain DuckDB SQL over the Gold fact table, independent of any metric layer:
-- the reference result that the metric definitions (MetricFlow, planned:
-- ADR-0025) and the UI must reproduce. Its result for the demo data and for the
-- test data is recorded in golden/demo.json and golden/small.json.
--
-- One row per currency and day (grain 'day'), and one row per currency over all
-- days (grain 'total', no date). The day is that on which the order's payment was
-- completed, in the store's time zone. Its column keeps the name that the recorded
-- results have, order_date_local: in all three data sets every order is paid when
-- it is placed, so the two days are the same.
--
-- Definitions (founder, 2026-12-30; ADR-0025, decision 3):
--   counted orders       orders that are paid in full and whose latest status is
--                        not 'cancelled' (placed, shipped, delivered)
--   gross_revenue        sum of line_amount of the counted orders' lines
--   returned_amount      sum of refund_amount of those lines (returns)
--   total_revenue        gross_revenue - returned_amount
--   order_count          number of counted orders
--   average_order_value  total_revenue / order_count, rounded half up to cents
-- Amounts are attributed to that day, also when a return or a cancellation
-- arrives later, so the figures of recent days change as later batches arrive.
with counted_lines as (
    select currency, payment_completed_date_local as order_date_local, order_id, line_amount, refund_amount
    from lake.gold.fct_order_items
    where order_status <> 'cancelled' and payment_completed_date_local is not null
),

metrics as (
    select
        currency,
        case when grouping(order_date_local) = 1 then 'total' else 'day' end as grain,
        order_date_local,
        sum(line_amount) as gross_revenue,
        sum(refund_amount) as returned_amount,
        sum(line_amount - refund_amount) as total_revenue,
        count(distinct order_id) as order_count
    from counted_lines
    group by grouping sets ((currency, order_date_local), (currency))
)

select
    currency,
    grain,
    order_date_local,
    cast(gross_revenue as decimal(18, 2)) as gross_revenue,
    cast(returned_amount as decimal(18, 2)) as returned_amount,
    cast(total_revenue as decimal(18, 2)) as total_revenue,
    order_count,
    -- Exact: whole cents, rounded half up (total_revenue is never negative:
    -- a line's refund is at most its amount), then back to a decimal. Dividing
    -- a decimal in DuckDB gives a double, which could round a half cent wrongly.
    cast(
        cast((2 * cast(total_revenue * 100 as bigint) + order_count) // (2 * order_count) as decimal(18, 2)) * 0.01
        as decimal(18, 2)
    ) as average_order_value
from metrics
order by currency, grain, order_date_local
