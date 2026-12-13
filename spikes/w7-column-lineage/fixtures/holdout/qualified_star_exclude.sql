select o.* exclude (amount), s.* exclude (store_id)
from src.orders as o
inner join src.stores as s on o.store_id = s.store_id
