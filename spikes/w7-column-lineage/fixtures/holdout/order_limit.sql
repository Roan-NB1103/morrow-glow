select order_id, amount
from src.orders
order by amount desc
limit 10
