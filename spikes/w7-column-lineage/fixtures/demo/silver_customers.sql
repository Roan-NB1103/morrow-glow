-- One row per customer, its latest version (segment and city change over
-- time). The history for SCD Type 2 is built from Bronze in Gold, not here.
with bronze as (
    select * from bronze.raw_customers
),

typed as (
    select
        customer_id,
        first_name,
        last_name,
        email,
        segment,
        city,
        cast(signup_date as date) as signup_date,
        cast(created_at as timestamptz) as created_at,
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
            partition by customer_id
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
