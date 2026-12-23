{{ newest_records('workforce', 'employees', ['employeeId'], 'updatedAt') }}

select
    {{ json_text('record', 'employeeId') }} as employee_id,
    {{ json_text('record', 'hotelCode') }} as hotel_code,
    {{ json_text('record', 'firstName') }} as first_name,
    {{ json_text('record', 'lastName') }} as last_name,
    lower(trim({{ json_text('record', 'email') }})) as email,
    {{ json_text('record', 'department') }} as department,
    cast({{ json_text('record', 'startedOn') }} as date) as started_on,
    cast({{ json_text('record', 'leftOn') }} as date) as left_on,
    {{ utc(json_text('record', 'createdAt')) }} as created_at,
    {{ utc(json_text('record', 'updatedAt')) }} as updated_at
from latest
