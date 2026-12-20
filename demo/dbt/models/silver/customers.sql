-- One row per customer, its current state (README.md, "Silver"; ADR-0016).
-- Each run recomputes, from the whole Bronze history, every customer that has
-- a change in a load this run reads. With change events the change with the
-- highest _mg_seq is the latest; a customer whose latest change is a delete
-- keeps its last known attributes and gets is_deleted and deleted_at (soft
-- delete). Without change events, the row with the latest updated_at. Every
-- version, deletes included, is in customer_versions.
{{ config(unique_key='customer_id') }}

with recorded as (
    {{ recorded_rows('raw_customers') }}
),

history as (
    select * from recorded
    {%- if is_incremental() %}
    where customer_id in (select customer_id from recorded where {{ since_watermark() }})
    {%- endif %}
),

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
        _mg_op,
        _mg_seq,
        _mg_committed_at
    from history
),

{{ current_state('customer_id', ['customer_id', 'first_name', 'last_name', 'email', 'segment', 'city', 'signup_date', 'created_at'], 'typed') }}
