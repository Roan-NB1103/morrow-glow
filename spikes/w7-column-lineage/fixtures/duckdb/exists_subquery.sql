select o.order_id
from src.orders as o
where exists (
    select 1 from src.stores as s
    where s.store_id = o.store_id and s.timezone = 'Asia/Tokyo'
)
