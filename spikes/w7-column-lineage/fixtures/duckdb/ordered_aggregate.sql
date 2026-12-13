select customer_id, string_agg(order_id, ',' order by ordered_at) as order_ids
from src.orders
group by customer_id
