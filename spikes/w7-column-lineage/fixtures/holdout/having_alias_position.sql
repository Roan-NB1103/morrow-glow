select customer_id as customer, count(distinct store_id) as stores, max(ordered_at) as last_order
from src.orders
group by 1
having stores > 1
