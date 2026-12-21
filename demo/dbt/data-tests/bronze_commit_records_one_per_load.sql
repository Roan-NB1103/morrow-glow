-- One commit record per load and Bronze table: Silver joins the records on
-- the load ID and the table name (ADR-0016 decision 7), so a second record
-- for the same load (a table that was dropped and created again keeps the
-- records of its first UUID) would make its record time ambiguous. Returns
-- the loads with more than one record.
{%- set relation = source('bronze', 'mg_load_commits') %}
{%- if execute and load_relation(relation) is none %}
select null as table_name, null as load_id, 0 as records where false
{%- else %}
select table_name, load_id, count(*) as records
from {{ relation }}
group by table_name, load_id
having count(*) > 1
{%- endif %}
