select order_id
from src.orders
where is_big(amount)
