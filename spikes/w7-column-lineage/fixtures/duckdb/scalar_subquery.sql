select
    o.order_id,
    (select s.timezone from src.stores as s where s.store_id = o.store_id) as timezone
from src.orders as o
