-- Every load in the change-log tables of Bronze has a commit record
-- (bronze.mg_load_commits; demo/ingestion/README.md, "Commit records"). Silver
-- leaves out the rows of a load without one, because their record time is not
-- known; the next `load` or `sync` of the ingestion fills a record that a
-- crash left out. Returns the loads without a record.
{%- for table in ['raw_customers', 'raw_products'] %}
select '{{ table }}' as table_name, bronze._dlt_load_id, count(*) as bronze_rows
from ({{ bronze_rows(table) }}) as bronze
left join ({{ commit_times(table) }}) as commits on commits.load_id = bronze._dlt_load_id
where commits.load_id is null
group by all
{{ 'union all' if not loop.last }}
{%- endfor %}
