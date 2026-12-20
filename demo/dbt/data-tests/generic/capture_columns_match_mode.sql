{#- The change columns follow the capture mode of each row of a Silver table
    (README.md, "Capture modes"). In a versions table (versions=true) a
    change_log row has _mg_op and _mg_seq and a timestamp row has neither; a
    full_load row has no _mg_seq, and _mg_op only as the delete that a full
    load implies, which is on line 0. In a current-state table a change_log
    row has _mg_seq; a timestamp row has none and is never deleted; a full_load
    row has none and is deleted only by such a delete. Applied to every Silver
    model (models/silver/_silver_models.yml). Returns the rows that break this,
    per capture mode. #}
{% test capture_columns_match_mode(model, versions=false) %}
select _mg_capture, count(*) as rows
from {{ model }}
{%- if versions %}
where (_mg_capture = 'change_log' and (_mg_op is null or _mg_seq is null))
    or (_mg_capture = 'timestamp' and (_mg_op is not null or _mg_seq is not null))
    or (_mg_capture = 'full_load' and (_mg_seq is not null
        or (_mg_op is not null and not (_mg_op = 'delete' and _mg_source_line = 0))))
{%- else %}
where (_mg_capture = 'change_log' and _mg_seq is null)
    or (_mg_capture = 'timestamp' and (_mg_seq is not null or is_deleted))
    or (_mg_capture = 'full_load' and (_mg_seq is not null or (is_deleted and _mg_source_line <> 0)))
{%- endif %}
group by all
{% endtest %}
