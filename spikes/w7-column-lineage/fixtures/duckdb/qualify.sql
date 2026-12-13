select order_id, customer_id, amount
from src.orders
qualify row_number() over (partition by customer_id order by ordered_at desc) = 1
