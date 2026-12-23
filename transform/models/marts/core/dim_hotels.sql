with hotels as (

    select * from {{ ref('hotels') }}

),

rooms as (

    select
        hotel_code,
        sum(rooms) as rooms
    from {{ ref('hotel_rooms') }}
    group by hotel_code

),

outlets as (

    select
        hotel_code,
        count(*) as outlets
    from {{ ref('outlets') }}
    group by hotel_code

)

select
    hotels.hotel_code,
    hotels.hotel_name,
    hotels.region,
    hotels.latitude,
    hotels.longitude,
    hotels.bank_holidays,
    cast(rooms.rooms as integer) as rooms,
    cast(outlets.outlets as integer) as outlets
from hotels
inner join rooms on hotels.hotel_code = rooms.hotel_code
left join outlets on hotels.hotel_code = outlets.hotel_code
