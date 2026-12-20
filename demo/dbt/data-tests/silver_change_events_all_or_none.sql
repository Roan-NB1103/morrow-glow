-- A versions table comes either from a source with change events (every row
-- has _mg_op and _mg_seq) or from one without them (none has): the two rules
-- of README.md, "Change events", cannot be mixed for one table. Returns the
-- tables that mix them, for instance batches without [cdc] loaded after
-- batches with it.
{%- for model in ['customer_versions', 'product_versions'] %}
select
    '{{ model }}' as model,
    count(*) filter (where _mg_op is not null and _mg_seq is not null) as with_change_events,
    count(*) filter (where _mg_op is null or _mg_seq is null) as without
from {{ ref(model) }}
having count(*) filter (where _mg_op is not null and _mg_seq is not null) > 0
    and count(*) filter (where _mg_op is null or _mg_seq is null) > 0
{{ 'union all' if not loop.last }}
{%- endfor %}
