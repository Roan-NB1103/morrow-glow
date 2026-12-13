select t.id, t.ts, p.price, t.qty * p.price as notional
from src.trades as t
asof join src.prices as p
    on t.symbol = p.symbol and t.ts >= p.ts
