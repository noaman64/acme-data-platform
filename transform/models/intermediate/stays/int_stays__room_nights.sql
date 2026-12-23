with stays as (

    select * from {{ ref('int_stays__enriched') }}
    where status in ('in house', 'checked out')

),

days as (

    select cast(date_day as date) as night
    from {{ ref('int_dates') }}

),

business_dates as (

    select * from {{ ref('stg_pms__business_dates') }}

),

rooms as (

    select * from {{ ref('stg_pms__room_assignments') }}

)

select
    stays.stay_no,
    days.night,
    stays.hotel_code,
    stays.guest_no,
    stays.booking_id,
    rooms.room_no,
    stays.room_type,
    stays.package_code,
    stays.adults,
    stays.children,
    {{ money('stays.nightly_rate - stays.nightly_food_amount') }} as room_amount,
    stays.nightly_food_amount as package_food_amount,
    stays.nightly_rate as total_amount
from stays
inner join days
    on stays.arrival_date <= days.night
    -- The day they leave is not a night.
    and stays.departure_date > days.night
inner join business_dates
    on stays.hotel_code = business_dates.hotel_code
    -- Guests who are still here have only stayed the nights that are finished.
    and days.night < business_dates.business_date
left join rooms
    on
        stays.stay_no = rooms.stay_no
        and days.night >= rooms.from_date
        and days.night < rooms.to_date
