select * exclude (tags, scores, info, addr, payload, c_red, c_blue) replace (price * qty as price)
from src.items
