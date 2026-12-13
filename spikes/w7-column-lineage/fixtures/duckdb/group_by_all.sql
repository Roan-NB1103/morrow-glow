select store_id, status, sum(amount) as total, count(*) as orders
from src.orders
group by all
