-- Every load in the Bronze tables has a commit record (bronze.mg_load_commits;
-- demo/ingestion/README.md, "Commit records"). Silver leaves out the rows of a
-- load without one, because their record time is not known; the next `load`
-- or `sync` of the ingestion fills a record that a crash left out. Returns the
-- loads without a record.
{%- set tables = ['raw_stores', 'raw_products', 'raw_customers', 'raw_orders', 'raw_order_items', 'raw_payments', 'raw_returns'] %}
{%- for table in tables %}
select '{{ table }}' as table_name, bronze._dlt_load_id, count(*) as bronze_rows
from ({{ bronze_rows(table) }}) as bronze
left join ({{ commit_times(table) }}) as commits on commits.load_id = bronze._dlt_load_id
where commits.load_id is null
group by all
{{ 'union all' if not loop.last }}
{%- endfor %}
