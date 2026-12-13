select
    t.id,
    coalesce(t.name, t.info.name, 'unknown') as display_name,
    case when t.qty > (select avg(qty) from src.items) then 'high' else 'low' end as qty_band
from src.items as t
