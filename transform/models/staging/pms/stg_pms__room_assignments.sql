{{ pms_current('room_assignments', 'assignment_no') }}

select
    assignment_no,
    stay_no,
    room_no,
    from_date,
    to_date,
    created_at,
    updated_at
from current_rows
