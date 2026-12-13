select
    id,
    list_transform(tags, lambda t: upper(t)) as upper_tags,
    list_filter(scores, lambda s: s > threshold) as high_scores,
    [s * 2 for s in scores if s > 0] as doubled
from src.items
