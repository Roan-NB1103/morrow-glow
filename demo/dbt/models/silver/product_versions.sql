-- Every version of every product, one row per version, deletes included as
-- tombstones (README.md, "Silver" and "Capture modes"; ADR-0016). Built like
-- customer_versions: the version key is built from _mg_seq for a change
-- event, and from updated_at and the attributes for a timestamp row. Each
-- version carries its source time (updated_at), its record time
-- (_mg_committed_at) and its capture mode and segment.
{{ config(unique_key='product_version_id') }}

with recorded as (
    {{ recorded_rows('raw_products') }}
),

incoming as (
    select * from recorded
    {%- if is_incremental() %}
    where {{ since_watermark() }}
    {%- endif %}
),

typed as (
    select
        -- The source's own sequence number or text, so the key does not depend
        -- on formatting or the session time zone.
        {{ version_key('product_id', ['product_name', 'category', 'unit_price', 'currency']) }} as product_version_id,
        product_id,
        product_name,
        category,
        cast(unit_price as decimal(18, 2)) as unit_price,
        currency,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        {{ tracking_columns() }}
    from incoming
),

{{ latest_per_key('product_version_id', 'typed') }}
