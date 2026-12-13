select order_id, store_timezone(store_id) as timezone
from src.orders
