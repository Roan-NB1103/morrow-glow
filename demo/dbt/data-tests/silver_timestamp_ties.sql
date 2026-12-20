-- Warning, not an error: whole rows (a timestamp source or a full load) with
-- the same key and the same updated_at but different contents (README.md, "Capture modes"). The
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
    '_mg_op', '_mg_seq', '_mg_source_ts', '_mg_tx_id', '_mg_capture', '_mg_full_load_at', '_mg_committed_at'] %}
{%- for table, key in tables.items() %}
select
    '{{ table }}' as table_name,
    cast(tie.{{ key }} as varchar) as key_value,
    tie.updated_at,
    tie.contents,
    tie.updated_at = latest.updated_at as decides_current_state
from (
    select {{ key }}, cast(updated_at as timestamptz) as updated_at,
        count(distinct md5(to_json(source_row)::varchar)) as contents
    from (
        select * exclude ({{ added | join(', ') }})
        from ({{ recorded_rows(table, key) }})
        where _mg_capture in ('timestamp', 'full_load') and _mg_op is null
    ) as source_row
    group by {{ key }}, cast(updated_at as timestamptz)
    having count(distinct md5(to_json(source_row)::varchar)) > 1
) as tie
inner join (
    select {{ key }}, max(cast(updated_at as timestamptz)) as updated_at
    from ({{ recorded_rows(table, key) }})
    group by {{ key }}
) as latest on latest.{{ key }} = tie.{{ key }}
{{ 'union all' if not loop.last }}
{%- endfor %}
