-- Every version of every customer: one row per customer and updated_at. The
-- source emits a customer again in full whenever segment or city changes, so
-- each row is a version. Silver's customers model keeps only the latest one;
-- this history feeds the Gold dimension dim_customer_scd2. Names and e-mail
-- addresses are left out: the history only needs what changes over time.
with bronze as (
    select * from bronze.raw_customers
),

typed as (
    select
        -- The source's own timestamp text, so the key does not depend on
        -- formatting or the session time zone.
        customer_id || '@' || updated_at as customer_version_id,
        customer_id,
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
            partition by customer_version_id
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
