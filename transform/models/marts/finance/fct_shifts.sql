select
    shift_id,
    employee_id,
    hotel_code,
    department,
    shift_date,
    is_missed,
    forgot_to_clock_out,
    hours_planned,
    hours_worked,
    cost
from {{ ref('int_shifts__costed') }}
