-- Consent is checked here, right before the list leaves the warehouse.
with guests as (

    select * from {{ ref('mart_guest_profiles') }}
    where can_be_emailed

),

hotels as (

    select * from {{ ref('dim_hotels') }}

),

coming_back as (

    select distinct versions.guest_id
    from {{ ref('fct_bookings') }} as bookings
    inner join {{ ref('dim_guests') }} as versions on bookings.guest_key = versions.guest_key
    where
        bookings.status <> 'cancelled'
        and bookings.arrival_date >= {{ today() }}

)

select
    guests.guest_id,
    guests.email,
    guests.first_name,
    guests.home_region,
    guests.loyalty_tier,
    hotels.hotel_name as favourite_hotel,
    guests.stays,
    guests.last_night as last_stayed_on
from guests
inner join hotels on guests.favourite_hotel_code = hotels.hotel_code
left join coming_back on guests.guest_id = coming_back.guest_id
where
    -- A guest who left exactly a year ago is not on the list until tomorrow.
    guests.last_night < {{ dbt.dateadd('month', -12, today()) }}
    and coming_back.guest_id is null
