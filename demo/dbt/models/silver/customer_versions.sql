-- Every version of every customer: one row per customer and updated_at. The
-- source emits a customer again in full whenever segment or city changes, so
-- each row is a version. Silver's customers model keeps only the latest one;
-- this history feeds the Gold dimension dim_customer_scd2. Names and e-mail
-- addresses are left out: the history only needs what changes over time.
{{ config(unique_key='customer_version_id') }}

with bronze as (
    {{ bronze_rows('raw_customers') }}
),

typed as (
    select
        -- The source's own timestamp text, so the key does not depend on
        -- formatting or the session time zone.
        customer_id || '@' || updated_at as customer_version_id,
        customer_id,
        segment,
        city,
        cast(signup_date as date) as signup_date,
        cast(created_at as timestamptz) as created_at,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }}
    from bronze
),

{{ latest_per_key('customer_version_id', 'typed') }}
