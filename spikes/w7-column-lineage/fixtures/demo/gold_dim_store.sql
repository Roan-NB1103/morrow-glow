-- Grain: one row per store. Stores do not change in the demo data, so this is
-- the current state of silver.stores.
select
    store_id,
    store_name,
    store_type,
    timezone,
    opened_on,
    updated_at
from silver.stores
