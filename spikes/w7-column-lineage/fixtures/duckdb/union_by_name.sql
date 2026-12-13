select order_id, amount, 'live' as source from src.orders
union all by name
select 'none' as source, store_id as order_id
from src.stores
