-- SCD2: a customer has exactly one current version, the one without an end,
-- unless its latest change is a delete (silver.customers.is_deleted): then it
-- has none, its last window ending at the delete (Databricks AUTO CDC, SCD
-- Type 2). Returns the customers that break this.
-- Dagster shows this test as a check of dim_customer_scd2 (meta.dagster.ref,
-- dagster-dbt's rule for a singular test without exactly one parent; it checks
-- dim_customer_scd2 against silver.customers).
{{ config(meta={'dagster': {'ref': {'name': 'dim_customer_scd2'}}}) }}
select
    coalesce(versions.customer_id, customers.customer_id) as customer_id,
    versions.current_versions,
    customers.is_deleted
from (
    select
        customer_id,
        count(*) filter (where is_current) as current_versions,
        count(*) filter (where is_current is distinct from (valid_to is null)) as mismatched
    from {{ ref('dim_customer_scd2') }}
    group by customer_id
) as versions
full outer join {{ ref('customers') }} as customers on customers.customer_id = versions.customer_id
where versions.mismatched > 0
    or coalesce(versions.current_versions, 0) <> case when customers.is_deleted then 0 else 1 end
