{#-
  Shared parts of the Gold models (README.md, "Gold").

  local_date(ts, tz): the calendar date of a UTC timestamp in an IANA time
  zone, for example the store's. DuckDB's timezone() turns a timestamp with
  time zone into the wall-clock time of that zone (time zone data from ICU,
  built into libduckdb).
-#}

{% macro local_date(ts, tz) -%}
    cast(timezone({{ tz }}, {{ ts }}) as date)
{%- endmacro %}
