select id, unnest(tags) as tag
from src.items
