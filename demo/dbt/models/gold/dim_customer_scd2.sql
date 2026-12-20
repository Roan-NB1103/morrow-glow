-- Grain: one row per customer version (SCD Type 2). A version is valid from
-- its updated_at (inclusive) to the next version's updated_at (exclusive);
-- the current version has no end. Versions are ordered as Silver orders
-- changes (macros/silver.sql, change_order): by capture segment, then by
-- _mg_seq in a change-log segment, so two changes in the same second are
-- ordered and the earlier one gets an empty window (ADR-0016, "As-of rules"),
-- and by updated_at, then arrival, in a timestamp segment. A version whose
-- updated_at is earlier than the previous version's (a mode switch with an
-- older source time) gets a window that ends before it starts; the as-of
-- rules of ADR-0016 stage 1, item 4 decide that case. Tombstones (deletes) are not versions here:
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
window customer_history as (
    partition by customer_id
    order by _mg_capture_segment, _mg_seq, updated_at, cast(_dlt_load_id as decimal(20, 6)), _mg_source_file, _mg_source_line
)
