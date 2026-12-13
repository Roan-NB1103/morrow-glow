select
    store_id,
    count(*) filter (where status = 'cancelled') as cancelled,
    sum(amount) filter (where status <> 'cancelled') as revenue
from src.orders
group by store_id
