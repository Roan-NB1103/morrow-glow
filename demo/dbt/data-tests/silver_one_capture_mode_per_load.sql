-- One capture mode per Bronze load and table (README.md, "Capture modes"): the
-- ingestion applies the mode that bronze.toml declares for the table to every
-- row of a load, so a load with two modes means a Bronze table written by
-- something else, whose rows do not say how they were captured. Returns those
-- loads.
{%- set tables = ['raw_stores', 'raw_products', 'raw_customers', 'raw_orders', 'raw_order_items', 'raw_payments', 'raw_returns'] %}
{%- for table in tables %}
select '{{ table }}' as table_name, _dlt_load_id, list(distinct _mg_capture order by _mg_capture) as modes
from ({{ recorded_rows(table) }})
group by _dlt_load_id
having count(distinct _mg_capture) > 1
{{ 'union all' if not loop.last }}
{%- endfor %}
