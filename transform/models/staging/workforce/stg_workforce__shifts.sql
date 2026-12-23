{{ newest_records('workforce', 'shifts', ['shiftId'], 'updatedAt') }}

select
    {{ json_text('record', 'shiftId') }} as shift_id,
    {{ json_text('record', 'employeeId') }} as employee_id,
    {{ json_text('record', 'hotelCode') }} as hotel_code,
    {{ utc(json_text('record', 'startsAt')) }} as starts_at,
    {{ utc(json_text('record', 'endsAt')) }} as ends_at,
    {{ utc(json_text('record', 'createdAt')) }} as created_at,
    {{ utc(json_text('record', 'updatedAt')) }} as updated_at
from latest
