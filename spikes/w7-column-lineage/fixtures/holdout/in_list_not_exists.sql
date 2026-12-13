select s.store_id, s.timezone
from src.stores as s
where s.timezone in ('Asia/Tokyo', 'Europe/Berlin')
    and not exists (
        select 1 from src.orders as o
        where o.store_id = s.store_id and o.status = 'cancelled'
    )
