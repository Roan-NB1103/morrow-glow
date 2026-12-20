-- SCD2: no window ends before it starts. A version that a later one superseded
-- has an empty window (valid_from = valid_to; ADR-0016, "As-of rules", and
-- models/gold/dim_customer_scd2.sql). The versions in effect, in version
-- order, have no gap and no overlap: each window ends where the next one
-- starts, and the last one has no end. Returns the versions that break this.
with windows as (
    select
        *,
        valid_to is null or valid_to > valid_from as in_effect
    from {{ ref('dim_customer_scd2') }}
),

ordered as (
    select
        *,
        lead(valid_from) over (
            partition by customer_id, in_effect
            order by version_number
        ) as next_valid_from
    from windows
)

select customer_version_id, valid_from, valid_to, next_valid_from
from ordered
where valid_from > valid_to
    or (in_effect and valid_to is distinct from next_valid_from)
