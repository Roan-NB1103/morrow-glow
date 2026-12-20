-- The change columns follow the capture mode of each row (README.md, "Capture
-- modes"). In the versions tables a change_log row has _mg_op and _mg_seq and
-- a timestamp row has neither; in the current-state tables a change_log row
-- has _mg_seq and a timestamp row has none and is never deleted. Returns the
-- rows that break this, per table.
{%- set versions = ['customer_versions', 'product_versions'] %}
{%- set models = ['stores', 'products', 'customers', 'orders', 'order_items', 'payments', 'returns'] + versions %}
{%- for model in models %}
select '{{ model }}' as model, _mg_capture, count(*) as rows
from {{ ref(model) }}
{%- if model in versions %}
where (_mg_capture = 'change_log' and (_mg_op is null or _mg_seq is null))
    or (_mg_capture = 'timestamp' and (_mg_op is not null or _mg_seq is not null))
{%- else %}
where (_mg_capture = 'change_log' and _mg_seq is null)
    or (_mg_capture = 'timestamp' and (_mg_seq is not null or is_deleted))
{%- endif %}
group by all
{{ 'union all' if not loop.last }}
{%- endfor %}
