with days as (

    select cast(date_day as date) as date_day
    from {{ ref('int_dates') }}

),

holidays as (

    select
        holiday_date,
        max(case when nation = 'england_and_wales' then 1 else 0 end) = 1 as is_england_and_wales,
        max(case when nation = 'scotland' then 1 else 0 end) = 1 as is_scotland
    from {{ ref('bank_holidays') }}
    group by holiday_date

)

select
    days.date_day,
    cast(extract(year from days.date_day) as integer) as year_number,
    cast(extract(quarter from days.date_day) as integer) as quarter_number,
    cast(extract(month from days.date_day) as integer) as month_number,
    cast({{ dbt.date_trunc('month', 'days.date_day') }} as date) as month_start,
    cast({{ dbt.date_trunc('week', 'days.date_day') }} as date) as week_start,
    -- 1 is Monday.
    cast(extract(isodow from days.date_day) as integer) as day_of_week,
    extract(isodow from days.date_day) >= 6 as is_weekend,
    coalesce(holidays.is_england_and_wales, false) as is_bank_holiday_england_and_wales,
    coalesce(holidays.is_scotland, false) as is_bank_holiday_scotland
from days
left join holidays on days.date_day = holidays.holiday_date
