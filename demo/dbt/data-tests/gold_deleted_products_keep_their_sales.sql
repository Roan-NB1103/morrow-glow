-- A deleted product keeps its past sales in Gold: a delete is a soft delete
-- (ADR-0016), so every Silver order line of a product that dim_product marks
-- deleted is in fct_order_items with the same quantity and amount, and revenue
-- totals do not change when a product is deleted. Returns the lines that are
-- missing, extra or different. tests/check_gold.py checks that the data has
-- such products with sales, so that this test is not passing on nothing.
-- Dagster shows this test as a check of fct_order_items (meta.dagster.ref,
-- dagster-dbt's rule for a singular test without exactly one parent).
{{ config(meta={'dagster': {'ref': {'name': 'fct_order_items'}}}) }}
with deleted as (
    select product_id from {{ ref('dim_product') }} where is_deleted
),

silver as (
    select i.order_item_id, i.quantity, i.line_amount
    from {{ ref('order_items') }} as i
    inner join deleted as d on i.product_id = d.product_id
),

gold as (
    select f.order_item_id, f.quantity, f.line_amount
    from {{ ref('fct_order_items') }} as f
    inner join deleted as d on f.product_id = d.product_id
)

select
    coalesce(s.order_item_id, g.order_item_id) as order_item_id,
    s.quantity as silver_quantity,
    g.quantity as gold_quantity,
    s.line_amount as silver_amount,
    g.line_amount as gold_amount
from silver as s
full outer join gold as g on s.order_item_id = g.order_item_id
where s.quantity is distinct from g.quantity or s.line_amount is distinct from g.line_amount
