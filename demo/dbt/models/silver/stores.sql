-- One row per store in its current state. S01 is the online store (UTC); the
-- physical stores carry an IANA time zone, used for local dates in Gold.
-- Built like every current-state model (README.md, "Silver" and "Capture
-- modes"): each run recomputes, from the whole Bronze history, every store
-- with a change in a load this run reads, by the rules of its capture mode
-- (macros/silver.sql, current_state). As a timestamp source, the row with the
-- latest updated_at; as a change log, the latest change, with deletes kept as
-- soft deletes (is_deleted, deleted_at).
{{ config(unique_key='store_id') }}

with {{ touched_history('raw_stores', 'store_id') }},

typed as (
    select
        store_id,
        store_name,
        store_type,
        timezone,
        cast(opened_on as date) as opened_on,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        {{ tracking_columns() }}
    from history
),

{{ current_state('store_id', ['store_id', 'store_name', 'store_type', 'timezone', 'opened_on'], 'typed') }}
