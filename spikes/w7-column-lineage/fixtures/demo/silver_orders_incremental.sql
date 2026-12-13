-- One row per order, its latest status: placed, then shipped and delivered,
-- or cancelled. Late-arriving orders keep their original updated_at and still
-- arrive with a later load, which bronze_rows reads.
with bronze as (
    select * from bronze.raw_orders
    where cast(_dlt_load_id as decimal(20, 6)) >= (select coalesce(max(cast(_dlt_load_id as decimal(20, 6))), 0) from silver.orders)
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
        cast(_mg_batch_date as date) as _mg_batch_date,
        _mg_source_file,
        _mg_source_line,
        _dlt_load_id
    from bronze
),

candidates as (
    select * from typed
    union all by name
    select * from silver.orders
    where order_id in (select order_id from typed)
),

ranked as (
    select
        *,
        row_number() over (
            partition by order_id
            order by
                updated_at desc,
                cast(_dlt_load_id as decimal(20, 6)) desc,
                _mg_source_file desc,
                _mg_source_line desc
        ) as _mg_rank
    from candidates
)

select * exclude (_mg_rank)
from ranked
where _mg_rank = 1
