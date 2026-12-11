-- Synthetic rows only. Incremental append: each run adds the next batch,
-- selected with the run variable "batch" (1 or 2).
{{ config(materialized='incremental', incremental_strategy='append', catalog_name='lake') }}
select * from (values
    (1, 1, 'signup'),
    (2, 1, 'login'),
    (3, 2, 'purchase'),
    (4, 2, 'refund')
) as t(event_id, batch, kind)
where batch <= {{ var('batch', 1) }}
{% if is_incremental() %}
  and batch > (select coalesce(max(batch), 0) from {{ this }})
{% endif %}
