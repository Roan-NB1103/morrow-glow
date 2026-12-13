with recursive tree as (
    select id, parent_id, name, 1 as depth
    from src.nodes
    where parent_id is null
    union all
    select n.id, n.parent_id, n.name, t.depth + 1
    from src.nodes as n
    inner join tree as t on n.parent_id = t.id
)
select id, name, depth
from tree
