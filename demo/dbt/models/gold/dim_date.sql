-- Grain: one row per calendar day, from the earliest to the latest local date
-- of any order or payment (dates in the store's time zone). The range only
-- grows: merged on the date, a day once present stays.
{{ config(unique_key='date_day') }}

with local_dates as (
    select {{ local_date('o.ordered_at', 's.timezone') }} as day
    from {{ ref('orders') }} as o
    inner join {{ ref('stores') }} as s on o.store_id = s.store_id
    union all
    select {{ local_date('p.paid_at', 's.timezone') }} as day
    from {{ ref('payments') }} as p
    inner join {{ ref('orders') }} as o on p.order_id = o.order_id
    inner join {{ ref('stores') }} as s on o.store_id = s.store_id
),

days as (
    select cast(unnest(generate_series(
        cast(min(day) as timestamp), cast(max(day) as timestamp), interval 1 day
    )) as date) as date_day
    from local_dates
    having count(*) > 0
)

select
    date_day,
    cast(year(date_day) as bigint) as year,
    cast(quarter(date_day) as bigint) as quarter,
    cast(month(date_day) as bigint) as month,
    monthname(date_day) as month_name,
    cast(day(date_day) as bigint) as day_of_month,
    cast(isodow(date_day) as bigint) as iso_day_of_week,
    dayname(date_day) as day_name,
    cast(isoyear(date_day) as bigint) as iso_year,
    cast(weekofyear(date_day) as bigint) as iso_week,
    isodow(date_day) in (6, 7) as is_weekend
from days
