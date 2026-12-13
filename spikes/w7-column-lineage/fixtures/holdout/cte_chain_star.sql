with base as (
    select o.*, s.timezone
    from src.orders as o
    left join src.stores as s using (store_id)
),
ranked as (
    select
        * exclude (status),
        rank() over (partition by store_id order by amount desc) as amount_rank
    from base
    where status <> 'cancelled'
)
select order_id, store_id, timezone, amount_rank
from ranked
where amount_rank <= 3
