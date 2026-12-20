-- Every version of every product: one row per change, deletes included as
-- tombstones (README.md, "Silver"; ADR-0016). Built like customer_versions:
-- the version key is built from _mg_seq with change events, else from the
-- product key and the source's updated_at text. Each version carries its
-- source time (updated_at) and its record time (_mg_committed_at).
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
        case
            when _mg_seq is null then product_id || '@' || updated_at
            else product_id || '#' || cast(_mg_seq as varchar)
        end as product_version_id,
        product_id,
        product_name,
        category,
        cast(unit_price as decimal(18, 2)) as unit_price,
        currency,
        cast(updated_at as timestamptz) as updated_at,
        {{ provenance_columns() }},
        _mg_op,
        _mg_seq,
        _mg_committed_at
    from incoming
),

{{ latest_per_key('product_version_id', 'typed') }}
