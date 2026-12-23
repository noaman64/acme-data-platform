{{ newest_records('workforce', 'pay_rates', ['employeeId', 'validFrom'], 'updatedAt') }}

select
    {{ json_text('record', 'employeeId') }} as employee_id,
    cast({{ json_text('record', 'validFrom') }} as date) as valid_from,
    {{ money(json_text('record', 'hourlyRate')) }} as hourly_rate,
    {{ utc(json_text('record', 'createdAt')) }} as created_at,
    {{ utc(json_text('record', 'updatedAt')) }} as updated_at
from latest
