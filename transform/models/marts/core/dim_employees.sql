select
    employee_id,
    hotel_code,
    first_name,
    last_name,
    department,
    started_on,
    left_on,
    left_on is null as is_current
from {{ ref('stg_workforce__employees') }}
