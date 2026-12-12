-- SCD2: every customer has exactly one current version, and it is the one
-- without an end. Returns the customers that break this.
select customer_id, count(*) filter (where is_current) as current_versions
from {{ ref('dim_customer_scd2') }}
group by customer_id
having count(*) filter (where is_current) <> 1
    or count(*) filter (where is_current and valid_to is not null) > 0
