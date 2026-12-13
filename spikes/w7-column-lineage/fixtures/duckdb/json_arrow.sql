select id, payload ->> '$.customer.id' as customer_id, payload -> 'lines' as lines
from src.items
