select customer_id, list(order_id order by ordered_at) as order_ids, len(list(order_id)) as orders
from src.orders
group by customer_id
