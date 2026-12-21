-- _mg_seq is one sequence over the source (ADR-0016): no two versions of the
-- change-log tables share a sequence number. A duplicate would make the order
-- of changes undefined. Returns the sequence numbers used more than once.
-- Dagster shows this test as a check of customer_versions (meta.dagster.ref,
-- dagster-dbt's rule for a singular test without exactly one parent; it reads
-- both versions tables).
{{ config(meta={'dagster': {'ref': {'name': 'customer_versions'}}}) }}
select _mg_seq, count(*) as versions, list(version_id order by version_id) as version_ids
from (
    select _mg_seq, customer_version_id as version_id from {{ ref('customer_versions') }}
    union all
    select _mg_seq, product_version_id from {{ ref('product_versions') }}
)
where _mg_seq is not null
group by _mg_seq
having count(*) > 1
