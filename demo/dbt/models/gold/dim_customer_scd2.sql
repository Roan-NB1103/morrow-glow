-- Grain: one row per customer version (SCD Type 2). A version is valid from
-- its valid_from (inclusive) to its valid_to (exclusive); the current version
-- has no end.
--
-- The rules are those of Databricks AUTO CDC with STORED AS SCD TYPE 2
-- (README.md, "Gold"):
-- - A customer's changes, deletes included, are taken in Silver's sequence
--   (macros/silver.sql, change_order): source time, then _mg_seq, then
--   arrival. A change that arrives late is inserted into the history at its
--   place in that sequence; the history is recomputed, not kept as it was.
-- - A change opens a new version when it is the customer's first change, the
--   first change after a delete, or when a tracked column (segment, city,
--   signup_date) differs from the change before it. A change that leaves them
--   unchanged opens no version.
-- - A version ends where the next version starts, or at a delete. After a
--   delete the customer has no version until it is inserted again, and no
--   current version if the delete is its latest change.
-- - Two changes in the same instant: the earlier one in the sequence keeps
--   its row with an empty window (valid_from = valid_to; ADR-0016, "As-of
--   rules").
-- Recomputed in full on every run from silver.customer_versions. A late change
-- can replace the change that opened a version (and so its key) or remove a
-- version, so each customer's history is replaced as a whole: dbt's
-- delete+insert on customer_id, not a merge on the version key, which would
-- leave the replaced rows behind. customer_version_id is the key of the change
-- that opened the version.
{{ config(incremental_strategy='delete+insert', unique_key='customer_id') }}

with changes as (
    select
        *,
        coalesce(_mg_op = 'delete', false) as is_delete,
        row_number() over (
            partition by customer_id
            order by
                updated_at,
                _mg_seq nulls first,
                cast(_dlt_load_id as decimal(20, 6)),
                _mg_source_file,
                _mg_source_line
        ) as position
    from {{ ref('customer_versions') }}
),

compared as (
    select
        *,
        lag(position) over by_position is null as is_first,
        coalesce(lag(is_delete) over by_position, false) as follows_delete,
        (segment, city, signup_date) is distinct from (
            lag(segment) over by_position, lag(city) over by_position, lag(signup_date) over by_position
        ) as tracked_changed
    from changes
    window by_position as (partition by customer_id order by position)
),

-- The changes that open a version, and the deletes that close one.
boundaries as (
    select
        *,
        not is_delete and (is_first or follows_delete or tracked_changed) as opens_version
    from compared
    where is_delete or is_first or follows_delete or tracked_changed
),

windows as (
    select
        *,
        lead(updated_at) over (partition by customer_id order by position) as ends_at
    from boundaries
)

select
    customer_version_id,
    customer_id,
    cast(row_number() over (partition by customer_id order by position) as bigint) as version_number,
    segment,
    city,
    signup_date,
    updated_at as valid_from,
    ends_at as valid_to,
    ends_at is null as is_current
from windows
where opens_version
