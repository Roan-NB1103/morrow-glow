-- One row per store, its latest version. S01 is the online store (UTC); the
-- physical stores carry an IANA time zone, used for local dates in Gold.
with bronze as (
    select * from bronze.raw_stores
),

typed as (
    select
        store_id,
        store_name,
        store_type,
        timezone,
        cast(opened_on as date) as opened_on,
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
            partition by store_id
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
