-- SCD2: a customer's versions have non-overlapping windows with no gap: each
-- window ends where the next one starts, and starts before it ends. Returns
-- the versions that break this.
with ordered as (
    select
        *,
        lead(valid_from) over (partition by customer_id order by valid_from) as next_valid_from
    from {{ ref('dim_customer_scd2') }}
)

select customer_version_id, valid_from, valid_to, next_valid_from
from ordered
where valid_to is distinct from next_valid_from
    or valid_from >= valid_to
