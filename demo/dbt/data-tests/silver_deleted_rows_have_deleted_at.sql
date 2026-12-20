-- Soft deletes (ADR-0016): a current-state row is deleted exactly when it has
-- a delete time, and that time is the source time of its latest change.
-- Returns the rows that break this.
{%- for model, key in [('customers', 'customer_id'), ('products', 'product_id')] %}
select '{{ model }}' as model, {{ key }} as key, is_deleted, deleted_at, updated_at
from {{ ref(model) }}
where is_deleted is distinct from (deleted_at is not null)
    or deleted_at is distinct from case when is_deleted then updated_at end
{{ 'union all' if not loop.last }}
{%- endfor %}
