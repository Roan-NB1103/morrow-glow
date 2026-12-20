-- The rules of current_state (macros/silver.sql; README.md, "Capture modes")
-- on hand-written changes, where the order of the landing lines contradicts
-- the sequence numbers, changes arrive late with earlier source times, and
-- two timestamp rows tie. The generator's data alone shows none of this. All
-- values are synthetic; customer IDs C9xxxxx are not in the generator's data.
-- The capture mode of each row is given here. Returns the rows that differ
-- from the expected ones (missing, extra or with another value).
--
-- One sequence for every row of a key, whatever its capture mode (source
-- time, then _mg_seq, then arrival), as Databricks AUTO CDC's SEQUENCE BY;
-- a change older than the current one goes into the history only (SCD Type 1:
-- late changes older than the current version do not change it).
-- Change logs:
-- C900005: two changes in the same second; the later one (sequence 12) is on
--          the earlier line and is the current state.
-- C900006: inserted, then deleted: deleted, with the insert's attributes and
--          the delete's time and provenance.
-- C900007: deleted, then inserted again: live, with the re-insert's attributes.
-- C900008: an update (sequence 15) that arrives in a later batch than the
--          delete (20) that follows it at the source: the delete decides,
--          and the update's attributes are the last known ones.
-- Timestamp source:
-- C900009: the latest updated_at, not the latest batch.
-- C900012: two rows with the same updated_at and different segments: the
--          later load decides (load 9.1, although its file is of an earlier
--          batch); the data test timestamp_ties lists such cases.
-- Mode switches:
-- C900010: timestamp, then change_log: the change event arrives later with an
--          earlier source time, so it is history; the timestamp row stays the
--          current state.
-- C900011: change_log with a delete, then a timestamp row with the insert's
--          source time: the delete is the latest change; at the same source
--          time a change event (with a sequence number) comes after a
--          timestamp row, so the insert gives the last known attributes.
-- It reads no table: its changes are written in the test, as customers. The
-- declared dependency below makes customers its one parent, so that it runs
-- after customers and Dagster shows it as a check of customers (dagster-dbt
-- finds a model's checks among the tests that depend on it).
-- depends_on: {{ ref('customers') }}
with typed as (
    select
        customer_id,
        segment,
        cast(updated_at as timestamptz) as updated_at,
        _mg_op,
        cast(_mg_seq as bigint) as _mg_seq,
        cast(_mg_batch_date as date) as _mg_batch_date,
        _mg_source_file,
        cast(_mg_source_line as bigint) as _mg_source_line,
        _dlt_load_id,
        cast(_mg_committed_at as timestamptz) as _mg_committed_at,
        _mg_capture
    from (values
        ('C900005', 'standard', '2026-03-01 08:00:00+00', 'insert', 3, '2026-03-01', 'customers/2026-03-01.jsonl', 1, '1.1', '2026-12-01 00:00:01+00', 'change_log'),
        ('C900005', 'gold', '2026-03-05 14:00:00+00', 'update', 12, '2026-03-05', 'customers/2026-03-05.jsonl', 1, '5.1', '2026-12-05 00:00:01+00', 'change_log'),
        ('C900005', 'plus', '2026-03-05 14:00:00+00', 'update', 11, '2026-03-05', 'customers/2026-03-05.jsonl', 2, '5.1', '2026-12-05 00:00:01+00', 'change_log'),
        ('C900006', 'plus', '2026-03-01 09:00:00+00', 'insert', 4, '2026-03-01', 'customers/2026-03-01.jsonl', 2, '1.1', '2026-12-01 00:00:01+00', 'change_log'),
        ('C900006', null, '2026-03-03 10:00:00+00', 'delete', 7, '2026-03-03', 'customers/2026-03-03.jsonl', 1, '3.1', '2026-12-03 00:00:01+00', 'change_log'),
        ('C900007', 'plus', '2026-03-01 10:00:00+00', 'insert', 5, '2026-03-01', 'customers/2026-03-01.jsonl', 3, '1.1', '2026-12-01 00:00:01+00', 'change_log'),
        ('C900007', null, '2026-03-02 10:00:00+00', 'delete', 6, '2026-03-02', 'customers/2026-03-02.jsonl', 1, '2.1', '2026-12-02 00:00:01+00', 'change_log'),
        ('C900007', 'gold', '2026-03-04 10:00:00+00', 'insert', 9, '2026-03-04', 'customers/2026-03-04.jsonl', 1, '4.1', '2026-12-04 00:00:01+00', 'change_log'),
        ('C900008', 'standard', '2026-03-01 11:00:00+00', 'insert', 8, '2026-03-01', 'customers/2026-03-01.jsonl', 4, '1.1', '2026-12-01 00:00:01+00', 'change_log'),
        ('C900008', 'plus', '2026-03-02 11:00:00+00', 'update', 15, '2026-03-06', 'customers/2026-03-06.jsonl', 1, '6.1', '2026-12-06 00:00:01+00', 'change_log'),
        ('C900008', null, '2026-03-03 11:00:00+00', 'delete', 20, '2026-03-04', 'customers/2026-03-04.jsonl', 2, '4.1', '2026-12-04 00:00:01+00', 'change_log'),
        ('C900009', 'standard', '2026-03-01 12:00:00+00', null, null, '2026-03-01', 'customers/2026-03-01.jsonl', 5, '1.1', '2026-12-01 00:00:01+00', 'timestamp'),
        ('C900009', 'gold', '2026-03-05 12:00:00+00', null, null, '2026-03-03', 'customers/2026-03-03.jsonl', 2, '3.1', '2026-12-03 00:00:01+00', 'timestamp'),
        ('C900009', 'plus', '2026-03-04 12:00:00+00', null, null, '2026-03-05', 'customers/2026-03-05.jsonl', 3, '5.1', '2026-12-05 00:00:01+00', 'timestamp'),
        ('C900012', 'standard', '2026-03-06 10:00:00+00', null, null, '2026-03-06', 'customers/2026-03-06.jsonl', 2, '6.1', '2026-12-06 00:00:01+00', 'timestamp'),
        ('C900012', 'plus', '2026-03-06 10:00:00+00', null, null, '2026-03-05', 'customers/2026-03-05.jsonl', 6, '9.1', '2026-12-09 00:00:01+00', 'timestamp'),
        ('C900010', 'standard', '2026-03-05 10:00:00+00', null, null, '2026-03-05', 'customers/2026-03-05.jsonl', 4, '5.1', '2026-12-05 00:00:01+00', 'timestamp'),
        ('C900010', 'gold', '2026-03-04 09:00:00+00', 'update', 30, '2026-03-07', 'customers/2026-03-07.jsonl', 1, '7.1', '2026-12-07 00:00:01+00', 'change_log'),
        ('C900011', 'plus', '2026-03-01 13:00:00+00', 'insert', 2, '2026-03-01', 'customers/2026-03-01.jsonl', 6, '1.1', '2026-12-01 00:00:01+00', 'change_log'),
        ('C900011', null, '2026-03-02 13:00:00+00', 'delete', 31, '2026-03-02', 'customers/2026-03-02.jsonl', 2, '2.1', '2026-12-02 00:00:01+00', 'change_log'),
        ('C900011', 'standard', '2026-03-01 13:00:00+00', null, null, '2026-03-08', 'customers/2026-03-08.jsonl', 1, '8.1', '2026-12-08 00:00:01+00', 'timestamp')
    ) as v(customer_id, segment, updated_at, _mg_op, _mg_seq, _mg_batch_date, _mg_source_file, _mg_source_line, _dlt_load_id,
        _mg_committed_at, _mg_capture)
),

got as (
    select * from (
        with typed as (select * from typed),
        {{ current_state('customer_id', ['customer_id', 'segment'], 'typed') }}
    )
),

expected as (
    select
        customer_id,
        segment,
        cast(updated_at as timestamptz) as updated_at,
        cast(_mg_batch_date as date) as _mg_batch_date,
        _mg_source_file,
        cast(_mg_source_line as bigint) as _mg_source_line,
        _dlt_load_id,
        is_deleted,
        cast(deleted_at as timestamptz) as deleted_at,
        cast(_mg_seq as bigint) as _mg_seq,
        cast(_mg_committed_at as timestamptz) as _mg_committed_at,
        _mg_capture
    from (values
        ('C900005', 'gold', '2026-03-05 14:00:00+00', '2026-03-05', 'customers/2026-03-05.jsonl', 1, '5.1', false, null, 12, '2026-12-05 00:00:01+00', 'change_log'),
        ('C900006', 'plus', '2026-03-03 10:00:00+00', '2026-03-03', 'customers/2026-03-03.jsonl', 1, '3.1', true, '2026-03-03 10:00:00+00', 7, '2026-12-03 00:00:01+00', 'change_log'),
        ('C900007', 'gold', '2026-03-04 10:00:00+00', '2026-03-04', 'customers/2026-03-04.jsonl', 1, '4.1', false, null, 9, '2026-12-04 00:00:01+00', 'change_log'),
        ('C900008', 'plus', '2026-03-03 11:00:00+00', '2026-03-04', 'customers/2026-03-04.jsonl', 2, '4.1', true, '2026-03-03 11:00:00+00', 20, '2026-12-04 00:00:01+00', 'change_log'),
        ('C900009', 'gold', '2026-03-05 12:00:00+00', '2026-03-03', 'customers/2026-03-03.jsonl', 2, '3.1', false, null, null, '2026-12-03 00:00:01+00', 'timestamp'),
        ('C900012', 'plus', '2026-03-06 10:00:00+00', '2026-03-05', 'customers/2026-03-05.jsonl', 6, '9.1', false, null, null, '2026-12-09 00:00:01+00', 'timestamp'),
        ('C900010', 'standard', '2026-03-05 10:00:00+00', '2026-03-05', 'customers/2026-03-05.jsonl', 4, '5.1', false, null, null, '2026-12-05 00:00:01+00', 'timestamp'),
        ('C900011', 'plus', '2026-03-02 13:00:00+00', '2026-03-02', 'customers/2026-03-02.jsonl', 2, '2.1', true, '2026-03-02 13:00:00+00', 31, '2026-12-02 00:00:01+00', 'change_log')
    ) as v(customer_id, segment, updated_at, _mg_batch_date, _mg_source_file, _mg_source_line, _dlt_load_id, is_deleted, deleted_at,
        _mg_seq, _mg_committed_at, _mg_capture)
)

select coalesce(got.customer_id, expected.customer_id) as customer_id, got is null as missing, expected is null as extra
from got
full outer join expected on got.customer_id = expected.customer_id
where got.customer_id is null
    or expected.customer_id is null
    or (got.segment, got.updated_at, got._mg_batch_date, got._mg_source_file, got._mg_source_line, got._dlt_load_id,
        got.is_deleted, got.deleted_at, got._mg_seq, got._mg_committed_at, got._mg_capture)
    is distinct from
       (expected.segment, expected.updated_at, expected._mg_batch_date, expected._mg_source_file, expected._mg_source_line,
        expected._dlt_load_id, expected.is_deleted, expected.deleted_at, expected._mg_seq, expected._mg_committed_at,
        expected._mg_capture)
