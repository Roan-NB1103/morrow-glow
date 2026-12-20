-- SCD2: a customer's versions, in version order, have non-overlapping windows
-- with no gap: each window ends where the next one starts, and none ends
-- before it starts. A version superseded in the same second has an empty
-- window (valid_from = valid_to; ADR-0016, "As-of rules"). Returns the
-- versions that break this.
with ordered as (
    select
        *,
        lead(valid_from) over (partition by customer_id order by version_number) as next_valid_from
    from {{ ref('dim_customer_scd2') }}
)

select customer_version_id, valid_from, valid_to, next_valid_from
from ordered
where valid_to is distinct from next_valid_from
    or valid_from > valid_to
