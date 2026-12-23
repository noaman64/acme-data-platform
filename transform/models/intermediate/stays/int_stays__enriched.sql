with stays as (

    select * from {{ ref('stg_pms__stays') }}

),

bookings as (

    select * from {{ ref('stg_booking__bookings') }}

),

packages as (

    select * from {{ ref('package_prices') }}

),

with_package as (

    select
        stays.*,
        bookings.booking_id,
        -- If the front desk's code is wrong, the online booking has the right one.
        case
            when stays.has_known_package then stays.package_code
            else bookings.package_code
        end as real_package_code
    from stays
    left join bookings on stays.booking_ref = bookings.booking_ref

)

select
    with_package.stay_no,
    with_package.guest_no,
    with_package.booking_id,
    with_package.booking_ref,
    with_package.booking_ref is null as is_walk_in,
    with_package.hotel_code,
    with_package.status,
    with_package.room_type,
    with_package.real_package_code as package_code,
    with_package.arrival_date,
    with_package.departure_date,
    with_package.adults,
    with_package.children,
    with_package.nightly_rate,
    -- Nobody knows a few walk-in guests' packages. Count those as room only.
    {{ money('coalesce(packages.food_per_adult_night, 0) * with_package.adults') }}
        as nightly_food_amount,
    with_package.checked_in_at,
    with_package.checked_out_at,
    with_package.created_at,
    with_package.updated_at
from with_package
left join packages on with_package.real_package_code = packages.package_code
