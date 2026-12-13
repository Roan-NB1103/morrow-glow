select i.id, u.score
from src.items as i, unnest(i.scores) as u(score)
