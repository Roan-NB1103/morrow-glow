-- One row per payment event: a payment at checkout, or a refund after a
-- cancellation or a return. Events do not change; this removes duplicates.
with bronze as (
    select * from bronze.raw_payments
),

typed as (
    select
        payment_id,
        order_id,
        payment_type,
        method,
        cast(amount as decimal(18, 2)) as amount,
        currency,
        cast(paid_at as timestamptz) as paid_at,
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
            partition by payment_id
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
