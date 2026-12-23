{{ newest_records('workforce', 'clock_ins', ['clockInId'], 'updatedAt') }}

select
    {{ json_text('record', 'clockInId') }} as clock_in_id,
    {{ json_text('record', 'shiftId') }} as shift_id,
    {{ utc(json_text('record', 'clockedInAt')) }} as clocked_in_at,
    {{ utc(json_text('record', 'clockedOutAt')) }} as clocked_out_at,
    {{ utc(json_text('record', 'createdAt')) }} as created_at,
    {{ utc(json_text('record', 'updatedAt')) }} as updated_at
from latest
