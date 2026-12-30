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
