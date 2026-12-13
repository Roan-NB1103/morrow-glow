select
    id,
    {'name': name, 'city': city} as card,
    addr.zip as zip,
    info.*
from src.items
