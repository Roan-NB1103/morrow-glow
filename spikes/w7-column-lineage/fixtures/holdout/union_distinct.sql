select store_id, 'order' as kind from src.orders
union
select store_id, 'store' as kind from src.stores
