-- SCD2 (Databricks AUTO CDC, SCD Type 2; models/gold/dim_customer_scd2.sql):
-- no window ends before it starts, and in version order each window ends
-- where the next one starts. The exceptions are deletes: a window may end at
-- a delete of the customer (silver.customer_versions), and the next version,
-- if any, starts at a later re-insert. Only the current version has no end.
-- A version superseded in the same instant has an empty window (valid_from =
-- valid_to; ADR-0016, "As-of rules"). Returns the versions that break this.
-- Dagster shows this test as a check of dim_customer_scd2 (meta.dagster.ref,
-- dagster-dbt's rule for a singular test without exactly one parent; it checks
-- dim_customer_scd2 against silver.customer_versions).
{{ config(meta={'dagster': {'ref': {'name': 'dim_customer_scd2'}}}) }}
with ordered as (
    select
        *,
        lead(valid_from) over (partition by customer_id order by version_number) as next_valid_from
    from {{ ref('dim_customer_scd2') }}
),

deletes as (
    select distinct customer_id, updated_at as deleted_at
    from {{ ref('customer_versions') }}
    where _mg_op = 'delete'
)

select ordered.customer_version_id, ordered.valid_from, ordered.valid_to, ordered.next_valid_from
from ordered
left join deletes
    on deletes.customer_id = ordered.customer_id
    and deletes.deleted_at = ordered.valid_to
where ordered.valid_from > ordered.valid_to
    or (ordered.valid_to is null and ordered.next_valid_from is not null)
    or (
        ordered.valid_to is not null
        and ordered.valid_to is distinct from ordered.next_valid_from
        and (deletes.deleted_at is null or ordered.next_valid_from < ordered.valid_to)
    )
