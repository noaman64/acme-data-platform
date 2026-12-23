with nights as (

    select * from {{ ref('int_stays__room_nights') }}

),

guests as (

    select * from {{ ref('int_guests__matched') }}
    where source_system = 'pms'

),

versions as (

    select * from {{ ref('dim_guests') }}

)

select
    nights.stay_no,
    nights.night as business_date,
    nights.hotel_code,
    versions.guest_key,
    nights.booking_id,
    nights.room_no,
    nights.room_type,
    nights.package_code,
    nights.adults,
    nights.children,
    nights.room_amount,
    nights.package_food_amount,
    nights.total_amount
from nights
inner join guests on cast(nights.guest_no as varchar) = guests.source_id
inner join versions
    on
        guests.guest_id = versions.guest_id
        and {{ utc('nights.night') }} >= versions.valid_from
        and ({{ utc('nights.night') }} < versions.valid_to or versions.valid_to is null)
