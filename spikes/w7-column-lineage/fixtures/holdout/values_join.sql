select o.order_id, m.label
from src.orders as o
inner join (
    values ('placed', 'open'), ('shipped', 'open'), ('delivered', 'closed')
) as m(status, label)
    on o.status = m.status
