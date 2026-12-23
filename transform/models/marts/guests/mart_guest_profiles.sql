with guests as (

    select * from {{ ref('int_guests__golden') }}

),

current_versions as (

    select * from {{ ref('dim_guests') }}
    where is_current

),

versions as (

    select
        guest_key,
        guest_id
    from {{ ref('dim_guests') }}

),

nights as (

    select
        versions.guest_id,
        nights.*
    from {{ ref('fct_room_nights') }} as nights
    inner join versions on nights.guest_key = versions.guest_key

),

stays as (

    select
        guest_id,
        count(distinct stay_no) as stays,
        count(*) as nights,
        sum(total_amount) as room_spend,
        min(business_date) as first_night,
        max(business_date) as last_night
    from nights
    group by guest_id

),

favourites as (

    select
        guest_id,
        hotel_code
    from nights
    group by guest_id, hotel_code
    qualify row_number() over (
        partition by guest_id
        order by count(*) desc, max(business_date) desc, hotel_code asc
    ) = 1

),

checks as (

    select
        versions.guest_id,
        sum(checks.amount) as outlet_spend,
        sum(case when checks.stay_no is not null then checks.amount else 0 end)
            as spend_during_stays
    from {{ ref('fct_epos_checks') }} as checks
    inner join versions on checks.guest_key = versions.guest_key
    group by versions.guest_id

),

bookings as (

    select
        versions.guest_id,
        count(*) as online_bookings,
        sum(case when bookings.status = 'cancelled' then 1 else 0 end) as cancelled_bookings
    from {{ ref('fct_bookings') }} as bookings
    inner join versions on bookings.guest_key = versions.guest_key
    group by versions.guest_id

)

select
    guests.guest_id,
    current_versions.first_name,
    current_versions.last_name,
    current_versions.email,
    current_versions.home_region,
    guests.loyalty_no is not null as is_loyalty_member,
    guests.loyalty_tier,
    guests.has_marketing_consent,
    guests.has_marketing_consent and guests.email is not null as can_be_emailed,
    cast(coalesce(bookings.online_bookings, 0) as integer) as online_bookings,
    cast(coalesce(bookings.cancelled_bookings, 0) as integer) as cancelled_bookings,
    cast(coalesce(stays.stays, 0) as integer) as stays,
    cast(coalesce(stays.nights, 0) as integer) as nights,
    {{ money('coalesce(stays.room_spend, 0)') }} as room_spend,
    {{ money('coalesce(checks.outlet_spend, 0)') }} as outlet_spend,
    {{ money('coalesce(stays.room_spend, 0) + coalesce(checks.outlet_spend, 0)') }} as total_spend,
    {{ ratio('checks.spend_during_stays', 'stays.stays') }} as outlet_spend_per_stay,
    stays.first_night,
    stays.last_night,
    favourites.hotel_code as favourite_hotel_code,
    guests.first_seen_at
from guests
inner join current_versions on guests.guest_id = current_versions.guest_id
left join stays on guests.guest_id = stays.guest_id
left join favourites on guests.guest_id = favourites.guest_id
left join checks on guests.guest_id = checks.guest_id
left join bookings on guests.guest_id = bookings.guest_id
