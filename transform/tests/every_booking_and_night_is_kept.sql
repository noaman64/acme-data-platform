-- Joining the guest must not lose or repeat a row.
select 'bookings' as what
where
    (select count(*) from {{ ref('fct_bookings') }})
    != (select count(*) from {{ ref('int_bookings__enriched') }})

union all

select 'room nights' as what
where
    (select count(*) from {{ ref('fct_room_nights') }})
    != (select count(*) from {{ ref('int_stays__room_nights') }})
