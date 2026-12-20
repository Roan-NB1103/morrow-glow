-- One capture mode per Bronze load and table (README.md, "Capture modes"): the
-- ingestion applies the mode that bronze.toml declares for the table to every
-- row of a load, so a load with two modes means a Bronze table written by
-- something else, whose rows do not say how they were captured. Returns those
-- loads.
{%- set tables = {
    'raw_stores': 'store_id', 'raw_products': 'product_id', 'raw_customers': 'customer_id', 'raw_orders': 'order_id',
    'raw_order_items': 'order_item_id', 'raw_payments': 'payment_id', 'raw_returns': 'return_id'} %}
{%- for table, key in tables.items() %}
select '{{ table }}' as table_name, _dlt_load_id, list(distinct _mg_capture order by _mg_capture) as modes
from ({{ recorded_rows(table, key) }})
group by _dlt_load_id
having count(distinct _mg_capture) > 1
{{ 'union all' if not loop.last }}
{%- endfor %}
