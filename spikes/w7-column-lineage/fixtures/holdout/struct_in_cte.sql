with packed as (
    select id, struct_pack(p := price, q := qty) as pq
    from src.items
)
select id, pq.p as unit_price, pq.p * pq.q as total
from packed
