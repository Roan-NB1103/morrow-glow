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

  Change logs (ADR-0016; README.md, "Change events"): customers and products.
  recorded_rows(table): every Bronze row of the table that has a commit record,
  with its record time _mg_committed_at (bronze.mg_load_commits, joined on the
  load ID and the table name) and the change-event columns, empty where the
  table has none. A row without a commit record is left out; the data test
  bronze_changes_have_commit_records fails until the ingestion fills it.
  current_state(key, columns, rows): one row per key from its whole history:
  the latest change decides whether the key is deleted, and the latest change
  that is not a delete gives its attributes.
-#}

{% macro load_id(column='_dlt_load_id') -%}
    cast({{ column }} as decimal(20, 6))
{%- endmacro %}

{#- No rows, with the columns declared for the source in _bronze_sources.yml. -#}
{% macro empty_source(table) -%}
    {%- set node = graph.sources['source.' ~ project_name ~ '.bronze.' ~ table] %}
    {%- if not node.columns %}
        {{ exceptions.raise_compiler_error('no columns declared for bronze.' ~ table ~ ' in _bronze_sources.yml') }}
    {%- endif %}
    select
        {%- for column in node.columns.values() %}
        cast(null as {{ column.data_type }}) as {{ column.name }}{{ ',' if not loop.last }}
        {%- endfor %}
    where false
{%- endmacro %}

{#- The loads that this incremental run reads: the latest one in Silver and later ones. -#}
{% macro since_watermark() -%}
    {{ load_id() }} >= (select coalesce(max({{ load_id() }}), 0) from {{ this }})
{%- endmacro %}

{% macro bronze_rows(table) -%}
    {%- set relation = source('bronze', table) -%}
    {#- Only when running: parsing has no connection to look the table up. -#}
    {%- if execute and load_relation(relation) is none %}
    {{ empty_source(table) }}
    {%- else %}
    select * from {{ relation }}
    {%- if is_incremental() %}
    where {{ since_watermark() }}
    {%- endif %}
    {%- endif %}
{%- endmacro %}

{#- The change-event columns of ADR-0016, as in Bronze. -#}
{% macro change_columns() -%}
    cast(null as varchar) as _mg_op,
    cast(null as bigint) as _mg_seq,
    cast(null as varchar) as _mg_source_ts,
    cast(null as varchar) as _mg_tx_id
{%- endmacro %}

{#- The commit time of each load of one Bronze table (no rows before the first record). -#}
{% macro commit_times(table) -%}
    {%- set relation = source('bronze', 'mg_load_commits') -%}
    {%- if execute and load_relation(relation) is none %}
    select cast(null as varchar) as load_id, cast(null as timestamptz) as committed_at where false
    {%- else %}
    select load_id, committed_at from {{ relation }} where table_name = '{{ table }}'
    {%- endif %}
{%- endmacro %}

{% macro recorded_rows(table) -%}
    {%- set relation = source('bronze', table) -%}
    select bronze.*, commits.committed_at as _mg_committed_at
    from (
        {%- if execute and load_relation(relation) is none %}
        {{ empty_source(table) }}
        {%- else %}
        {#- By name: a table loaded without change events gets them as empty columns. #}
        select * from {{ relation }}
        union all by name
        select {{ change_columns() }} where false
        {%- endif %}
    ) as bronze
    inner join ({{ commit_times(table) }}) as commits on commits.load_id = bronze._dlt_load_id
{%- endmacro %}

{#- The order of a key's changes, latest first: by _mg_seq where the source has
    change events (ADR-0016: never by time alone), else as latest_per_key. -#}
{% macro change_order() -%}
    _mg_seq desc nulls last,
    updated_at desc,
    {{ load_id() }} desc,
    _mg_source_file desc,
    _mg_source_line desc
{%- endmacro %}

{#- columns: the model's columns before updated_at, the key first, in the
    order of its YAML file. -#}
{% macro current_state(key, columns, rows) -%}
latest_change as (
    select * exclude (_mg_rank)
    from (
        select *, row_number() over (partition by {{ key }} order by {{ change_order() }}) as _mg_rank
        from {{ rows }}
    )
    where _mg_rank = 1
),

latest_state as (
    select * exclude (_mg_rank)
    from (
        select *, row_number() over (partition by {{ key }} order by {{ change_order() }}) as _mg_rank
        from {{ rows }}
        where _mg_op is distinct from 'delete'
    )
    where _mg_rank = 1
)

select
    change.{{ key }},
    {%- for column in columns if column != key %}
    state.{{ column }},
    {%- endfor %}
    change.updated_at,
    change._mg_batch_date,
    change._mg_source_file,
    change._mg_source_line,
    change._dlt_load_id,
    coalesce(change._mg_op = 'delete', false) as is_deleted,
    case when change._mg_op = 'delete' then change.updated_at end as deleted_at,
    change._mg_seq,
    change._mg_committed_at
from latest_change as change
left join latest_state as state on state.{{ key }} = change.{{ key }}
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
