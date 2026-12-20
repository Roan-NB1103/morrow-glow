-- The change columns follow the capture mode of each row (README.md, "Capture
-- modes"). In the versions tables a change_log row has _mg_op and _mg_seq and
-- a timestamp row has neither; a full_load row has no _mg_seq, and _mg_op only
-- as the delete that a full load implies, which is on line 0. In the
-- current-state tables a change_log row has _mg_seq; a timestamp row has none
-- and is never deleted; a full_load row has none and is deleted only by such a
-- delete. Returns the rows that break this, per table.
{%- set versions = ['customer_versions', 'product_versions'] %}
{%- set models = ['stores', 'products', 'customers', 'orders', 'order_items', 'payments', 'returns'] + versions %}
{%- for model in models %}
select '{{ model }}' as model, _mg_capture, count(*) as rows
from {{ ref(model) }}
{%- if model in versions %}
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
{{ 'union all' if not loop.last }}
{%- endfor %}
