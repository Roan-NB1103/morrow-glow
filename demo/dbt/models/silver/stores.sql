-- One row per store, its latest version. S01 is the online store (UTC); the
-- physical stores carry an IANA time zone, used for local dates in Gold.
{{ config(unique_key='store_id') }}

with bronze as (
    {{ bronze_rows('raw_stores') }}
),

typed as (
    select
        store_id,
        store_name,
        store_type,
        timezone,
        cast(opened_on as date) as opened_on,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }}
    from bronze
),

{{ latest_per_key('store_id', 'typed') }}
