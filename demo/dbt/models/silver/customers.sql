-- One row per customer in its current state (README.md, "Silver"; ADR-0016).
-- Segment and city change over time; every version is in customer_versions.
-- A customer whose latest change is a delete keeps its last known attributes
-- (soft delete).
-- Built like every current-state model (README.md, "Silver" and "Capture
-- modes"): each run recomputes, from the whole Bronze history, every customer
-- with a change in a load this run reads, by the rules of its capture mode
-- (macros/silver.sql, current_state). As a timestamp source, the row with the
-- latest updated_at; as a change log, the latest change, with deletes kept as
-- soft deletes (is_deleted, deleted_at).
{{ config(unique_key='customer_id') }}

with {{ touched_history('raw_customers', 'customer_id') }},

typed as (
    select
        customer_id,
        first_name,
        last_name,
        email,
        segment,
        city,
        cast(signup_date as date) as signup_date,
        cast(created_at as timestamptz) as created_at,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        {{ tracking_columns() }}
    from history
),

{{ current_state('customer_id', ['customer_id', 'first_name', 'last_name', 'email', 'segment', 'city', 'signup_date', 'created_at'], 'typed') }}
