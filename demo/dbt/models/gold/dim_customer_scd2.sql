-- Grain: one row per customer version (SCD Type 2). A version is valid from
-- its updated_at (inclusive) to the next version's updated_at (exclusive);
-- the current version has no end. Versions are ordered by _mg_seq where the
-- source has change events, so two changes in the same second are ordered
-- and the earlier one gets an empty window (ADR-0016, "As-of rules"); without
-- change events, by updated_at. Tombstones (deletes) are not versions here:
-- closing a customer's last window at its delete is ADR-0016 stage 1, item 4.
-- Recomputed in full on every run from silver.customer_versions and merged on
-- the version key, so a version that arrives late, or out of order, closes
-- and opens the right windows.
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
where _mg_op is distinct from 'delete'
window customer_history as (partition by customer_id order by _mg_seq, updated_at)
