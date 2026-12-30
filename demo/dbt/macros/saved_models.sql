{#-
  The models that people save in the SQL editor (ADR-0024; editor/server.py
  writes their settings). mg_writer may not drop a table (ADR-0013, decision
  2), so a saved model's table is emptied and filled again on every run.

  mg_refill, their incremental strategy: the delete and the insert are one
  transaction, so a reader sees the old rows until the new ones are there. dbt
  has run the model's query into temp_relation before: when the query fails,
  the table is not touched.

  mg_saved_model_setup, their pre-hook: closes the session's local files,
  which no model needs (the tables are on S3), and adds newly declared columns
  with their declared types. dbt would add them itself (on_schema_change), but
  with other types (README.md, "Known limitations").

  mg_saved_model_memory, their second pre-hook: the memory limit of a saved
  model's build. Twice the 512 MB of the editor's preview (editor/query.py),
  because a build also holds the whole result, which a preview cuts at 500
  rows, and writes it as Parquet (project choice). DuckDB has one limit for the
  whole run, so mg_memory_limit_back sets the one before again: after the
  model, and before each model of the project (dbt_project.yml), because
  nothing runs after a model that failed. RESET cannot do that: it reads the
  machine's memory from a file, which the closed session refuses.
-#}

{% macro get_incremental_mg_refill_sql(arg_dict) -%}
    {%- set columns = get_quoted_csv(arg_dict['dest_columns'] | map(attribute='name')) %}
    begin;
    delete from {{ arg_dict['target_relation'] }};
    insert into {{ arg_dict['target_relation'] }} ({{ columns }}) select {{ columns }} from {{ arg_dict['temp_relation'] }};
    commit;
{%- endmacro %}

{% macro mg_saved_model_setup() -%}
    {%- if execute and is_incremental() %}
        {%- set present = adapter.get_columns_in_relation(this) | map(attribute='name') | map('lower') | list %}
        {%- for column in model.columns.values() if column.name not in present %}
            {%- do run_query('alter table ' ~ this ~ ' add column ' ~ column.name ~ ' ' ~ column.data_type) %}
        {%- endfor %}
    {%- endif %}
    set disabled_filesystems = 'LocalFileSystem'
{%- endmacro %}

{#- The limit before the first saved model, kept in the run's own in-memory
    database: a session variable would not reach the next model. -#}
{% macro mg_run_memory_limit() -%}
    {%- do run_query("create table if not exists memory.main.mg_memory_limit as select current_setting('memory_limit') as value") %}
    {{- run_query("select value from memory.main.mg_memory_limit").rows[0][0] }}
{%- endmacro %}

{% macro mg_saved_model_memory() -%}
    {%- if execute %}
        {%- do mg_run_memory_limit() %}
    {%- endif %}
    set memory_limit = '1GB'
{%- endmacro %}

{% macro mg_memory_limit_back() -%}
    {%- if execute and graph.nodes.values() | selectattr('config.incremental_strategy', 'equalto', 'mg_refill') | list %}
    set memory_limit = '{{ mg_run_memory_limit() }}'
    {%- endif %}
{%- endmacro %}
