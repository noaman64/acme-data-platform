with bookings as (

    select * from {{ ref('stg_booking__bookings') }}

),

lines as (

    select
        booking_id,
        sum(rooms) as rooms,
        sum(rooms * nights) as room_nights
    from {{ ref('stg_booking__booking_lines') }}
    group by booking_id

),

payments as (

    select
        booking_id,
        sum(case when payment_kind = 'payment' then amount else 0 end) as paid_amount,
        sum(case when payment_kind = 'refund' then amount else 0 end) as refunded_amount
    from {{ ref('stg_booking__payments') }}
    where status = 'completed'
    group by booking_id

),

packages as (

    select * from {{ ref('package_prices') }}

),

with_food as (

    select
        bookings.*,
        coalesce(lines.rooms, 0) as rooms,
        coalesce(lines.room_nights, 0) as room_nights,
        -- The number of adults is per room.
        {{ money('lines.room_nights * bookings.adults * packages.food_per_adult_night') }}
            as package_food_amount,
        coalesce(payments.paid_amount, 0) as paid_amount,
        coalesce(payments.refunded_amount, 0) as refunded_amount
    from bookings
    left join lines on bookings.booking_id = lines.booking_id
    left join payments on bookings.booking_id = payments.booking_id
    left join packages on bookings.package_code = packages.package_code

)

select
    booking_id,
    booking_ref,
    account_id,
    hotel_code,
    status,
    channel,
    package_code,
    group_ref,
    arrival_date,
    departure_date,
    {{ time_between('day', 'arrival_date', 'departure_date') }} as nights,
    rooms,
    room_nights,
    adults,
    children,
    {{ money('total_amount - coalesce(package_food_amount, 0)') }} as room_amount,
    coalesce(package_food_amount, 0) as package_food_amount,
    total_amount,
    {{ money('paid_amount') }} as paid_amount,
    {{ money('refunded_amount') }} as refunded_amount,
    cancellation_fee,
    booked_at,
    cancelled_at,
    -- Goes back to when the row last changed, so late changes are found.
    updated_at,
    loaded_at
from with_food
