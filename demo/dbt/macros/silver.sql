{#-
  Shared parts of the Silver models (README.md, "Silver").

  bronze_rows(table): the Bronze rows that a run reads. On the first run all of
  them; afterwards the rows of the latest load that Silver already holds and of
  every later load. dlt's load ID is the time of the load, so a batch loaded
  late, or out of order, is still read. Reading the latest load again makes a
  run idempotent and costs one load's rows. A Bronze table that does not exist
  yet (no batch had rows for it) reads as no rows, with the columns declared in
  _bronze_sources.yml, so the Silver table is created empty.

  latest_per_key(key, rows): one row per key, the one with the latest
  updated_at. On an incremental run the rows that Silver holds for the same
  keys compete too, so an older version that arrives later never replaces a
  newer one. Ties (exact duplicates in Bronze) are broken by provenance, so
  the result does not depend on read order.
-#}

{% macro load_id(column='_dlt_load_id') -%}
    cast({{ column }} as decimal(20, 6))
{%- endmacro %}

{% macro bronze_rows(table) -%}
    {%- set relation = source('bronze', table) -%}
    {#- Only when running: parsing has no connection to look the table up. -#}
    {%- if execute and load_relation(relation) is none %}
    {%- set node = graph.sources['source.' ~ project_name ~ '.bronze.' ~ table] %}
    {%- if not node.columns %}
        {{ exceptions.raise_compiler_error('no columns declared for bronze.' ~ table ~ ' in _bronze_sources.yml') }}
    {%- endif %}
    select
        {%- for column in node.columns.values() %}
        cast(null as {{ column.data_type }}) as {{ column.name }}{{ ',' if not loop.last }}
        {%- endfor %}
    where false
    {%- else %}
    select * from {{ relation }}
    {%- if is_incremental() %}
    where {{ load_id() }} >= (select coalesce(max({{ load_id() }}), 0) from {{ this }})
    {%- endif %}
    {%- endif %}
{%- endmacro %}

{% macro latest_per_key(key, rows) -%}
candidates as (
    select * from {{ rows }}
    {%- if is_incremental() %}
    union all by name
    select * from {{ this }}
    where {{ key }} in (select {{ key }} from {{ rows }})
    {%- endif %}
),

ranked as (
    select
        *,
        row_number() over (
            partition by {{ key }}
            order by
                updated_at desc,
                {{ load_id() }} desc,
                _mg_source_file desc,
                _mg_source_line desc
        ) as _mg_rank
    from candidates
)

select * exclude (_mg_rank)
from ranked
where _mg_rank = 1
{%- endmacro %}

{#- The provenance columns that Silver keeps from Bronze (demo/ingestion). -#}
{% macro provenance_columns() -%}
    cast(_mg_batch_date as date) as _mg_batch_date,
    _mg_source_file,
    _mg_source_line,
    _dlt_load_id
{%- endmacro %}
