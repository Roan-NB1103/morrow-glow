-- Synthetic rows only. Incremental merge on customer_id: batch 2 changes the
-- tier of customer 2 and adds customer 3.
{{ config(materialized='incremental', incremental_strategy='merge', unique_key='customer_id', catalog_name='lake') }}
{% if var('batch', 1) == 1 %}
select * from (values (1, 'bronze'), (2, 'silver')) as t(customer_id, tier)
{% else %}
select * from (values (2, 'gold'), (3, 'bronze')) as t(customer_id, tier)
{% endif %}
