-- As-of reads (ADR-0016, "As-of rules"; README.md, "As-of queries").
--
-- Silver's versions tables are change feeds: one row per change, deletes as
-- tombstones, with the source time (updated_at) and the record time
-- (_mg_committed_at), like Delta Lake's change data feed. Their validity windows
-- are computed when read. Gold's dim_customer_scd2 stores its windows, like the
-- SCD Type 2 targets of Databricks AUTO CDC (__START_AT, __END_AT) and dbt
-- snapshots (dbt_valid_from, dbt_valid_to). Both use half-open windows
-- [valid_from, valid_to), so the same predicates apply to both.

-- The versions of a versions table with their windows: a version is valid from
-- its source time until the next change of its key in the key's one sequence
-- (change_order, as Silver orders changes); the latest version has no end.
-- recorded_by (a timestamptz expression) keeps only the versions recorded by
-- then, so the windows are those that the platform knew at that time.
-- Tombstones stay in the result (is_tombstone): their window is the deletion.
{% macro version_windows(relation, key, recorded_by=none) -%}
    select
        v.*,
        v.updated_at as valid_from,
        lag(v.updated_at) over (partition by v.{{ key }} order by {{ change_order('v.') }}) as valid_to,
        coalesce(v._mg_op = 'delete', false) as is_tombstone
    from {{ relation }} as v
    {%- if recorded_by is not none %}
    where v._mg_committed_at <= {{ recorded_by }}
    {%- endif %}
{%- endmacro %}

-- At an instant: the version valid at `at` (a timestamptz expression). A version
-- superseded within the same instant has an empty window and never matches.
-- On version_windows, also exclude tombstones: during a deletion there is no
-- version.
{% macro valid_at(at, prefix='') -%}
    {{ prefix }}valid_from <= {{ at }} and ({{ prefix }}valid_to is null or {{ at }} < {{ prefix }}valid_to)
{%- endmacro %}

-- At the end of a period whose exclusive end is end_exclusive: the version in
-- effect when the period ends. A change exactly at the end belongs to the next
-- period.
{% macro valid_at_period_end(end_exclusive, prefix='') -%}
    {{ prefix }}valid_from < {{ end_exclusive }}
    and ({{ prefix }}valid_to is null or {{ prefix }}valid_to >= {{ end_exclusive }})
{%- endmacro %}

-- The exclusive end of a local day (a date expression) in an IANA time zone,
-- as a timestamptz: the next local midnight in that zone.
{% macro day_end(local_day, tz) -%}
    ((cast({{ local_day }} as date) + 1)::timestamp at time zone '{{ tz }}')
{%- endmacro %}
