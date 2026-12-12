-- Grain: one row per customer version (SCD Type 2). A version is valid from
-- its updated_at (inclusive) to the next version's updated_at (exclusive);
-- the current version has no end. Recomputed in full on every run from
-- silver.customer_versions and merged on the version key, so a version that
-- arrives late, or out of order, closes and opens the right windows.
{{ config(unique_key='customer_version_id') }}

select
    customer_version_id,
    customer_id,
    cast(row_number() over customer_history as bigint) as version_number,
    segment,
    city,
    signup_date,
    updated_at as valid_from,
    lead(updated_at) over customer_history as valid_to,
    lead(updated_at) over customer_history is null as is_current
from {{ ref('customer_versions') }}
window customer_history as (partition by customer_id order by updated_at)
