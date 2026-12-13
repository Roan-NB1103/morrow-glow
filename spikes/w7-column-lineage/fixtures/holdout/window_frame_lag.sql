select
    order_id,
    amount - lag(amount) over w as delta,
    sum(amount) over (w rows between unbounded preceding and current row) as running_total
from src.orders
window w as (partition by customer_id order by ordered_at)
