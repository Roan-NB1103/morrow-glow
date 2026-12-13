-- One row per returned order line.
with bronze as (
    select * from bronze.raw_returns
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
            partition by return_id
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
