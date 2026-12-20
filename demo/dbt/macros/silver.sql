{#-
  Shared parts of the Silver models (README.md, "Silver" and "Capture modes").

  Every Bronze row records the capture mode it was loaded under (_mg_capture,
  from [capture] in demo/ingestion/bronze.toml): "timestamp" (the whole source
  row as of its updated_at; deletes are not visible) or "change_log" (one
  change event with _mg_op and _mg_seq, deletes included), or "full_load"
  (every row of the table as of _mg_full_load_at; the switch between the two
  modes starts with one). Rows loaded before _mg_capture existed get the mode
  from their change-event columns.

  recorded_rows(table, key): every Bronze row of the table that has a commit
  record, with its record time _mg_committed_at (bronze.mg_load_commits,
  joined on the load ID and the table name), its capture mode and the
  change-event columns, empty where the table has none; and the deletes that
  full loads imply (full_load_deletes). A row without a
  commit record is left out; the data test bronze_changes_have_commit_records
  fails until the ingestion fills it. A Bronze table that does not exist yet
  (no batch had rows for it) reads as no rows, with the columns declared in
  _bronze_sources.yml, so the Silver table is created empty.

  change_order(): the order of a key's changes, latest first: one sequence
  for every row of a table, whatever its capture mode, as the sequencing
  column of Databricks AUTO CDC (SEQUENCE BY STRUCT(...): the first field
  decides, the next ones break ties). The fields are the source time
  updated_at (UTC, checked for every row by the ingestion; a change log
  numbers its changes in the order of their source time), then _mg_seq (two
  changes of a change log in the same instant), then the arrival order (load,
  file, line). A change that arrives late with an earlier source time is
  older: it goes into the history and does not change the current state. Two
  rows of a timestamp source with the same key and updated_at are ordered by
  arrival, which the source does not guarantee: the data test
  silver_timestamp_ties lists those cases.

  current_state(key, columns, rows): one row per key from its whole history:
  the latest change decides whether the key is deleted, and the latest change
  that is not a delete gives its attributes (SCD Type 1 with soft deletes). A
  timestamp row is never a delete; a full load's row is not either, but a key
  that a full load misses gets a delete (full_load_deletes).

  latest_per_key(key, rows): one row per key (the versions tables' version
  key), the latest arrival. On an incremental run the rows that Silver holds
  for the same keys compete too, so the result does not depend on read order.

  full_load_deletes(rows, key): a key that a full load does not have is
  deleted at the full load's time, as Databricks AUTO CDC FROM SNAPSHOT treats
  a key missing from a newer snapshot and Fivetran's re-sync marks the rows it
  did not receive. Only a key that has a change before that time and whose
  latest change before it is not a delete; of several full loads after that
  change that miss the key, the first. The delete is a row of the full load:
  its load, batch, file and time, line 0 (no line of the file), capture mode
  full_load.

  bronze_rows(table): the Bronze rows that a run reads, for the data tests.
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

{#- The change-event columns of ADR-0016 and the capture mode, as in Bronze. -#}
{% macro change_columns() -%}
    cast(null as varchar) as _mg_op,
    cast(null as bigint) as _mg_seq,
    cast(null as varchar) as _mg_source_ts,
    cast(null as varchar) as _mg_tx_id,
    cast(null as varchar) as _mg_capture,
    cast(null as varchar) as _mg_full_load_at
{%- endmacro %}

{#- The columns that the Silver models carry from recorded_rows, after provenance. -#}
{% macro tracking_columns() -%}
    _mg_op,
    _mg_seq,
    _mg_committed_at,
    _mg_capture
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

{% macro recorded_rows(table, key) -%}
    {%- set relation = source('bronze', table) -%}
    with _mg_bronze as (
        {#- By name: a table loaded without change events, or before _mg_capture
            existed, gets those columns empty. #}
        {%- if execute and load_relation(relation) is none %}
        {{ empty_source(table) }}
        {%- else %}
        select * from {{ relation }}
        {%- endif %}
        union all by name
        select {{ change_columns() }} where false
    ),

    _mg_captured as (
        select * replace (
            coalesce(_mg_capture, case when _mg_seq is null then 'timestamp' else 'change_log' end) as _mg_capture
        )
        from _mg_bronze
    ),

    _mg_changes as (
        select * from _mg_captured
        union all by name
        {{ full_load_deletes('_mg_captured', key) }}
    )

    select captured.*, commits.committed_at as _mg_committed_at
    from _mg_changes as captured
    inner join ({{ commit_times(table) }}) as commits on commits.load_id = captured._dlt_load_id
{%- endmacro %}

{% macro change_order(prefix='') -%}
    {{ prefix }}updated_at desc,
    {{ prefix }}_mg_seq desc nulls last,
    {{ load_id(prefix ~ '_dlt_load_id') }} desc,
    {{ prefix }}_mg_source_file desc,
    {{ prefix }}_mg_source_line desc
{%- endmacro %}

{% macro full_load_deletes(rows, key) -%}
    select
        absent.{{ key }},
        absent._mg_full_at as updated_at,
        'delete' as _mg_op,
        absent._mg_full_batch_date as _mg_batch_date,
        absent._mg_full_file as _mg_source_file,
        cast(0 as bigint) as _mg_source_line,
        absent._mg_full_sha256 as _mg_source_sha256,
        absent._mg_full_load as _dlt_load_id,
        'full_load' as _mg_capture,
        absent._mg_full_at as _mg_full_load_at
    from (
        select
            *,
            row_number() over (
                partition by {{ key }}, _mg_last_load, _mg_last_file, _mg_last_line
                order by cast(_mg_full_at as timestamptz), {{ load_id('_mg_full_load') }}
            ) as _mg_first
        from (
            select
                full_load.*,
                change.{{ key }},
                change._mg_op as _mg_last_op,
                change._dlt_load_id as _mg_last_load,
                change._mg_source_file as _mg_last_file,
                change._mg_source_line as _mg_last_line,
                row_number() over (
                    partition by full_load._mg_full_load, change.{{ key }} order by {{ change_order('change.') }}
                ) as _mg_rank
            from (
                select
                    _dlt_load_id as _mg_full_load,
                    min(_mg_full_load_at) as _mg_full_at,
                    min(_mg_batch_date) as _mg_full_batch_date,
                    min(_mg_source_file) as _mg_full_file,
                    min(_mg_source_sha256) as _mg_full_sha256
                from {{ rows }}
                where _mg_capture = 'full_load'
                group by _dlt_load_id
            ) as full_load
            inner join {{ rows }} as change
                on cast(change.updated_at as timestamptz) < cast(full_load._mg_full_at as timestamptz)
        ) as before_full_load
        where _mg_rank = 1
            and _mg_last_op is distinct from 'delete'
            and not exists (
                select 1 from {{ rows }} as present
                where present._dlt_load_id = before_full_load._mg_full_load
                    and present.{{ key }} = before_full_load.{{ key }}
            )
    ) as absent
    where _mg_first = 1
{%- endmacro %}

{#- The version key of a versions table: the key and _mg_seq joined by "#" for a
    change event; for a timestamp row, the key and the source's updated_at text
    joined by "@", then "#" and the MD5 of the version's attributes as JSON
    (the source's own text), so that two rows with the same updated_at and
    different attributes are two versions and exact duplicates are one.
    attributes: the Bronze columns the versions table carries, besides the key
    and updated_at. -#}
{% macro version_key(key, attributes) -%}
    case
        when _mg_capture = 'change_log' then {{ key }} || '#' || cast(_mg_seq as varchar)
        else {{ key }} || '@' || updated_at || '#' || md5(to_json(struct_pack(
            {%- for column in attributes %}
            {{ column }} := {{ column }}{{ ',' if not loop.last }}
            {%- endfor %}
        ))::varchar)
    end
{%- endmacro %}

{#- The Silver body of a current-state model: the Bronze history of every key
    with a change in a load this run reads (all keys on the first run), typed
    by the model's select list. -#}
{% macro touched_history(table, key) -%}
recorded as (
    {{ recorded_rows(table, key) }}
),

history as (
    select * from recorded
    {%- if is_incremental() %}
    where {{ key }} in (select {{ key }} from recorded where {{ since_watermark() }})
    {%- endif %}
)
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
    change._mg_committed_at,
    change._mg_capture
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
