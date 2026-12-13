select distinct on (customer_id) customer_id, order_id, amount
from src.orders
order by customer_id, ordered_at desc
