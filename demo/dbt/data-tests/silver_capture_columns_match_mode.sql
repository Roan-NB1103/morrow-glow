-- The change columns follow the capture mode of each row (README.md, "Capture
-- modes"): a change_log row has _mg_op and _mg_seq, a timestamp row has
-- neither and is never deleted. Returns the rows that break this, per table.
{%- set models = ['stores', 'products', 'customers', 'orders', 'order_items', 'payments', 'returns', 'customer_versions', 'product_versions'] %}
{%- for model in models %}
select '{{ model }}' as model, _mg_capture, count(*) as rows
from {{ ref(model) }}
where (_mg_capture = 'change_log' and (_mg_op is null or _mg_seq is null))
    or (_mg_capture = 'timestamp' and (_mg_op is not null or _mg_seq is not null))
    {%- if model not in ['customer_versions', 'product_versions'] %}
    or (_mg_capture = 'timestamp' and is_deleted)
    {%- endif %}
group by all
{{ 'union all' if not loop.last }}
{%- endfor %}
