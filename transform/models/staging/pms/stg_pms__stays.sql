{{ pms_current('stays', 'stay_no') }},

codes as (

    select * from {{ ref('pms_codes') }}
    where code_set = 'stay_status'

)

select
    current_rows.stay_no,
    current_rows.guest_no,
    current_rows.hotel_code,
    current_rows.booking_ref,
    current_rows.group_code,
    codes.meaning as status,
    current_rows.room_type,
    current_rows.package_code,
    current_rows.package_code in ('RO', 'BB', 'DBB') as has_known_package,
    {{ money('current_rows.nightly_rate') }} as nightly_rate,
    current_rows.arrival_date,
    current_rows.departure_date,
    current_rows.adults,
    current_rows.children,
    current_rows.checked_in_at,
    current_rows.checked_out_at,
    current_rows.created_at,
    current_rows.updated_at
from current_rows
left join codes on current_rows.status = codes.code
