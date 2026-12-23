with hotels as (

    select * from {{ ref('dim_hotels') }}

),

room_nights as (

    select
        hotel_code,
        business_date,
        count(*) as rooms_sold,
        sum(room_amount) as room_revenue,
        sum(package_food_amount) as package_food_revenue
    from {{ ref('fct_room_nights') }}
    group by hotel_code, business_date

),

fees as (

    select
        hotel_code,
        business_date,
        sum(amount) as fee_revenue
    from {{ ref('int_folios__charges_classified') }}
    where charge_type in ('cancellation fee', 'no show fee')
    group by hotel_code, business_date

),

outlets as (

    select
        hotel_code,
        trading_day as business_date,
        sum(amount) as outlet_revenue,
        sum(covers) as covers
    from {{ ref('fct_epos_checks') }}
    group by hotel_code, trading_day

),

shifts as (

    select
        hotel_code,
        shift_date as business_date,
        sum(cost) as labour_cost
    from {{ ref('fct_shifts') }}
    group by hotel_code, shift_date

),

invoices as (

    select
        hotel_code,
        invoiced_on as business_date,
        sum(amount_gbp) as purchasing_cost
    from {{ ref('fct_invoice_lines') }}
    group by hotel_code, invoiced_on

),

weather as (

    select * from {{ ref('stg_open_meteo__daily_weather') }}

),

finished as (

    select
        hotel_code,
        business_date as open_day
    from {{ ref('stg_pms__business_dates') }}

),

-- One row for every hotel for every day, even if nothing was sold. Days that are not over
-- are left out.
days as (

    select
        hotels.hotel_code,
        hotels.rooms as rooms_available,
        dates.date_day as business_date,
        case hotels.bank_holidays
            when 'scotland' then dates.is_bank_holiday_scotland
            else dates.is_bank_holiday_england_and_wales
        end as is_bank_holiday
    from hotels
    inner join finished on hotels.hotel_code = finished.hotel_code
    inner join {{ ref('dim_date') }} as dates
        on
            finished.open_day > dates.date_day
            and dates.date_day >= (select min(room_nights.business_date) from room_nights)

),

added_up as (

    select
        days.*,
        coalesce(room_nights.rooms_sold, 0) as rooms_sold,
        coalesce(room_nights.room_revenue, 0) as room_revenue,
        coalesce(room_nights.package_food_revenue, 0) as package_food_revenue,
        coalesce(outlets.outlet_revenue, 0) as outlet_revenue,
        coalesce(fees.fee_revenue, 0) as fee_revenue,
        coalesce(shifts.labour_cost, 0) as labour_cost,
        coalesce(invoices.purchasing_cost, 0) as purchasing_cost,
        coalesce(outlets.covers, 0) as covers,
        weather.max_temperature_c,
        weather.rain_and_snow_mm,
        weather.sunshine_hours
    from days
    left join room_nights
        on
            days.hotel_code = room_nights.hotel_code
            and days.business_date = room_nights.business_date
    left join outlets
        on days.hotel_code = outlets.hotel_code and days.business_date = outlets.business_date
    left join fees on days.hotel_code = fees.hotel_code and days.business_date = fees.business_date
    left join shifts
        on days.hotel_code = shifts.hotel_code and days.business_date = shifts.business_date
    left join invoices
        on days.hotel_code = invoices.hotel_code and days.business_date = invoices.business_date
    left join weather
        on days.hotel_code = weather.hotel_code and days.business_date = weather.weather_date

),

totals as (

    select
        *,
        room_revenue + package_food_revenue + outlet_revenue + fee_revenue as total_revenue
    from added_up

)

select
    hotel_code,
    business_date,
    is_bank_holiday,
    {{ money('room_revenue') }} as room_revenue,
    {{ money('package_food_revenue') }} as package_food_revenue,
    {{ money('outlet_revenue') }} as outlet_revenue,
    {{ money('fee_revenue') }} as fee_revenue,
    {{ money('total_revenue') }} as total_revenue,
    {{ money('labour_cost') }} as labour_cost,
    {{ money('purchasing_cost') }} as purchasing_cost,
    {{ money('total_revenue - labour_cost - purchasing_cost') }} as operating_profit,
    cast(rooms_available as integer) as rooms_available,
    cast(rooms_sold as integer) as rooms_sold,
    {{ ratio('100.0 * rooms_sold', 'rooms_available') }} as occupancy_percent,
    {{ ratio('room_revenue', 'rooms_sold') }} as average_daily_rate,
    {{ ratio('room_revenue', 'rooms_available') }} as revpar,
    cast(covers as integer) as covers,
    {{ ratio('outlet_revenue', 'covers') }} as spend_per_cover,
    {{ ratio('100.0 * labour_cost', 'total_revenue') }} as labour_cost_percent,
    max_temperature_c,
    rain_and_snow_mm,
    sunshine_hours
from totals
