select
    employee_id,
    hotel_code,
    {{ hide_personal('first_name') }} as first_name,
    {{ hide_personal('last_name') }} as last_name,
    department,
    started_on,
    left_on,
    left_on is null as is_current
from {{ ref('stg_workforce__employees') }}
