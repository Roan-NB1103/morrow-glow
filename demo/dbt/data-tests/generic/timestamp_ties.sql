{#- Warning, not an error: whole rows of a Bronze table (a timestamp source or
    a full load) with the same key and the same updated_at but different
    contents (README.md, "Capture modes"). The source does not say which came
    last, so Silver orders them by arrival (load, file, line): both are
    versions in the versions tables, and the later arrival is the current
    state where the tie is at the key's latest updated_at
    (decides_current_state). Exact duplicates are not listed. Attached to the
    key column of the Silver table that reads the Bronze table `bronze` (the
    key has the same name in both). Returns one row per tie, so that someone
    can check the source. #}
{% test timestamp_ties(model, column_name, bronze) %}
{{ config(severity='warn') }}
{#- The columns that the ingestion and Silver add to a source row. #}
{%- set added = ['_mg_batch_date', '_mg_source_file', '_mg_source_line', '_mg_source_sha256', '_dlt_load_id', '_dlt_id',
    '_mg_op', '_mg_seq', '_mg_source_ts', '_mg_tx_id', '_mg_capture', '_mg_full_load_at', '_mg_committed_at'] %}
{%- set rows = recorded_rows(bronze, column_name) %}
select
    cast(tie.{{ column_name }} as varchar) as key_value,
    tie.updated_at,
    tie.contents,
    tie.updated_at = latest.updated_at as decides_current_state
from (
    select {{ column_name }}, cast(updated_at as timestamptz) as updated_at,
        count(distinct md5(to_json(source_row)::varchar)) as contents
    from (
        select * exclude ({{ added | join(', ') }})
        from ({{ rows }})
        where _mg_capture in ('timestamp', 'full_load') and _mg_op is null
    ) as source_row
    group by {{ column_name }}, cast(updated_at as timestamptz)
    having count(distinct md5(to_json(source_row)::varchar)) > 1
) as tie
inner join (
    select {{ column_name }}, max(cast(updated_at as timestamptz)) as updated_at
    from ({{ rows }})
    group by {{ column_name }}
) as latest on latest.{{ column_name }} = tie.{{ column_name }}
{% endtest %}
