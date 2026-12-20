{#- Soft deletes (ADR-0016): a row of a current-state table is deleted exactly
    when it has a delete time, and that time is the source time of its latest
    change. Applied to every current-state Silver model. Returns the rows that
    break this. #}
{% test deleted_rows_have_deleted_at(model) %}
select is_deleted, deleted_at, updated_at
from {{ model }}
where is_deleted is distinct from (deleted_at is not null)
    or deleted_at is distinct from case when is_deleted then updated_at end
{% endtest %}
