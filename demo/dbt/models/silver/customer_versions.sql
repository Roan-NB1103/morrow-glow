-- Every version of every customer: one row per change (README.md, "Silver";
-- ADR-0016). With change events each change is a version, deletes included as
-- tombstones (only the key, updated_at and the change columns are set), and
-- the version key is built from _mg_seq, so two changes in the same second
-- are two versions. Without change events, the source emits a customer again
-- in full whenever segment or city changes, and the version key is the
-- customer key with the source's updated_at text. Each version carries its
-- source time (updated_at) and its record time (_mg_committed_at). This
-- history feeds the Gold dimension dim_customer_scd2. Names and e-mail
-- addresses are left out: the history only needs what changes over time.
{{ config(unique_key='customer_version_id') }}

with recorded as (
    {{ recorded_rows('raw_customers') }}
),

incoming as (
    select * from recorded
    {%- if is_incremental() %}
    where {{ since_watermark() }}
    {%- endif %}
),

typed as (
    select
        -- The source's own sequence number or timestamp text, so the key does
        -- not depend on formatting or the session time zone.
        case
            when _mg_seq is null then customer_id || '@' || updated_at
            else customer_id || '#' || cast(_mg_seq as varchar)
        end as customer_version_id,
        customer_id,
        segment,
        city,
        cast(signup_date as date) as signup_date,
        cast(created_at as timestamptz) as created_at,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        _mg_op,
        _mg_seq,
        _mg_committed_at
    from incoming
),

{{ latest_per_key('customer_version_id', 'typed') }}
