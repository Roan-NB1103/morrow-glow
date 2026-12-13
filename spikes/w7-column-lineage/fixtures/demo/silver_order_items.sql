-- One row per order line, with the unit price at order time. Lines do not
-- change; this removes the duplicate rows of Bronze.
with bronze as (
    select * from bronze.raw_order_items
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
        cast(_mg_batch_date as date) as _mg_batch_date,
        _mg_source_file,
        _mg_source_line,
        _dlt_load_id
    from bronze
),

candidates as (
    select * from typed
),

ranked as (
    select
        *,
        row_number() over (
            partition by order_item_id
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
