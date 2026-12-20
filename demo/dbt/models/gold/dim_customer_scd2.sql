-- Grain: one row per customer version (SCD Type 2). A version is valid from
-- its updated_at (inclusive) to the start of the next version in effect
-- (exclusive); the current version has no end.
--
-- Version order (version_number) is the order in which the platform learned
-- the versions, as Silver orders changes (macros/silver.sql, change_order):
-- by capture segment, then by _mg_seq in a change-log segment, and by
-- updated_at, then arrival, in a timestamp segment.
--
-- A later version is a correction from its updated_at on (proposed rule,
-- README.md "Gold"): a version is superseded when a version learned later
-- starts at or before it. A superseded version keeps its row with an empty
-- window (valid_from = valid_to); two changes in the same second are the
-- simplest case (ADR-0016, "As-of rules"). After a capture-mode switch this
-- covers a change log that replays changes older than the last extract, and a
-- change whose updated_at is earlier than the version before it. The versions
-- in effect then follow each other in time without gap or overlap, and the
-- current version is the latest one learned, as in silver.customers.
--
-- Tombstones (deletes) are not versions here: closing a customer's last window
-- at its delete is ADR-0016 stage 1, item 4. Recomputed in full on every run
-- from silver.customer_versions and merged on the version key, so a version
-- that arrives late, or out of order, closes and opens the right windows.
{{ config(unique_key='customer_version_id') }}

with versions as (
    select
        *,
        row_number() over (
            partition by customer_id
            order by
                _mg_capture_segment,
                _mg_seq,
                updated_at,
                cast(_dlt_load_id as decimal(20, 6)),
                _mg_source_file,
                _mg_source_line
        ) as learned
    from {{ ref('customer_versions') }}
    where _mg_op is distinct from 'delete'
),

marked as (
    select
        *,
        -- The earliest start among the versions learned after this one.
        coalesce(
            min(updated_at) over (
                partition by customer_id
                order by learned desc
                rows between unbounded preceding and 1 preceding
            ) <= updated_at,
            false
        ) as superseded
    from versions
)

select
    customer_version_id,
    customer_id,
    cast(learned as bigint) as version_number,
    segment,
    city,
    signup_date,
    updated_at as valid_from,
    -- The versions in effect start later the later they were learned, so the
    -- next one learned is also the next one in time.
    case
        when superseded then updated_at
        else lead(updated_at) over (partition by customer_id, superseded order by learned)
    end as valid_to,
    learned = max(learned) over (partition by customer_id) as is_current
from marked
