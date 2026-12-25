-- Joining the guest must not lose or repeat a row.
--
-- int_bookings__enriched is a view, so it already has bookings that were loaded after
-- fct_bookings was built. Those are left out here, and checked once the table has them.
with built as (

    select max(loaded_at) as loaded_until from {{ ref('fct_bookings') }}

)

select 'missing booking' as what
from {{ ref('int_bookings__enriched') }} as expected
cross join built
left join {{ ref('fct_bookings') }} as kept on expected.booking_id = kept.booking_id
where
    kept.booking_id is null
    and (expected.loaded_at <= built.loaded_until or built.loaded_until is null)

union all

select 'repeated booking' as what
from {{ ref('fct_bookings') }}
group by booking_id
having count(*) > 1

union all

select 'room nights' as what
where
    (select count(*) from {{ ref('fct_room_nights') }})
    != (select count(*) from {{ ref('int_stays__room_nights') }})
