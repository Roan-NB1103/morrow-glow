-- Warning, not an error: rows of a timestamp source with the same key and the
-- same updated_at but different contents (README.md, "Capture modes"). The
-- source does not say which came last, so Silver orders them by arrival (load,
-- file, line): both are versions in the versions tables, and the later arrival
-- is the current state where the tie is at the key's latest updated_at
-- (decides_current_state). Exact duplicates are not listed. Returns one row
-- per tie, so that someone can check the source.
{{ config(severity='warn') }}
{%- set tables = {
    'raw_stores': 'store_id', 'raw_products': 'product_id', 'raw_customers': 'customer_id', 'raw_orders': 'order_id',
    'raw_order_items': 'order_item_id', 'raw_payments': 'payment_id', 'raw_returns': 'return_id'} %}
{#- The columns that the ingestion and Silver add to a source row. #}
{%- set added = ['_mg_batch_date', '_mg_source_file', '_mg_source_line', '_mg_source_sha256', '_dlt_load_id', '_dlt_id',
    '_mg_op', '_mg_seq', '_mg_source_ts', '_mg_tx_id', '_mg_capture', '_mg_committed_at', '_mg_capture_segment'] %}
{%- for table, key in tables.items() %}
select
    '{{ table }}' as table_name,
    cast(tie.{{ key }} as varchar) as key_value,
    tie.updated_at,
    tie.capture_segment,
    tie.contents,
    tie.updated_at = latest.updated_at and tie.capture_segment = latest.capture_segment as decides_current_state
from (
    select {{ key }}, cast(updated_at as timestamptz) as updated_at, _mg_segment as capture_segment,
        count(distinct md5(to_json(source_row)::varchar)) as contents
    from (
        select * exclude ({{ added | join(', ') }}), _mg_capture_segment as _mg_segment
        from ({{ recorded_rows(table) }})
        where _mg_capture = 'timestamp'
    ) as source_row
    group by {{ key }}, cast(updated_at as timestamptz), _mg_segment
    having count(distinct md5(to_json(source_row)::varchar)) > 1
) as tie
inner join (
    select {{ key }}, _mg_capture_segment as capture_segment, cast(updated_at as timestamptz) as updated_at
    from ({{ recorded_rows(table) }})
    qualify row_number() over (
        partition by {{ key }} order by _mg_capture_segment desc, cast(updated_at as timestamptz) desc
    ) = 1
) as latest on latest.{{ key }} = tie.{{ key }}
{{ 'union all' if not loop.last }}
{%- endfor %}
