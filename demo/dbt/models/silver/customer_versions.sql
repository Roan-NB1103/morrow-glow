-- Every version of every customer, one row per version (README.md, "Silver"
-- and "Capture modes"; ADR-0016). This history feeds the Gold dimension
-- dim_customer_scd2. Names and e-mail addresses are left out: the history
-- only needs what changes over time.
--   change_log rows: each change is a version, deletes included as tombstones
--     (only the key, updated_at and the change columns are set); the version
--     key is built from _mg_seq, so two changes in the same second are two
--     versions.
--   timestamp rows: each distinct (updated_at, attributes) of a customer is a
--     version: two rows with the same updated_at and different segment or
--     city are two versions, exact duplicates are one.
-- Each version carries its source time (updated_at), its record time
-- (_mg_committed_at) and its capture mode and segment.
{{ config(unique_key='customer_version_id') }}

with recorded as (
    {{ recorded_rows('raw_customers', 'customer_id') }}
),

incoming as (
    select * from recorded
    {%- if is_incremental() %}
    where {{ since_watermark() }}
        -- A delete that a full load implies, for a key that a later load touched
        -- (a late change can call for it after the full load was read).
        or (_mg_capture = 'full_load' and _mg_op = 'delete'
            and customer_id in (select customer_id from recorded where {{ since_watermark() }}))
    {%- endif %}
),

typed as (
    select
        -- The source's own sequence number or text, so the key does not depend
        -- on formatting or the session time zone.
        {{ version_key('customer_id', ['segment', 'city', 'signup_date', 'created_at']) }} as customer_version_id,
        customer_id,
        segment,
        city,
        cast(signup_date as date) as signup_date,
        cast(created_at as timestamptz) as created_at,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        {{ tracking_columns() }}
    from incoming
),

{{ latest_per_key('customer_version_id', 'typed') }}
