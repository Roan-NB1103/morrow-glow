-- One row per customer, its latest version (segment and city change over
-- time). The history for SCD Type 2 is built from Bronze in Gold, not here.
{{ config(unique_key='customer_id') }}

with bronze as (
    {{ bronze_rows('raw_customers') }}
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
        {{ provenance_columns() }}
    from bronze
),

{{ latest_per_key('customer_id', 'typed') }}
