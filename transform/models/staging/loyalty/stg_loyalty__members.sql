{{ newest_copy('loyalty', 'members') }}

select
    {{ json_text('record', 'member_no') }} as member_no,
    lower(trim({{ json_text('record', 'email') }})) as email,
    {{ json_text('record', 'phone') }} as phone,
    {{ json_text('record', 'full_name') }} as full_name,
    upper(replace({{ json_text('record', 'postcode') }}, ' ', '')) as postcode,
    cast({{ json_text('record', 'date_of_birth') }} as date) as date_of_birth,
    {{ json_text('record', 'tier') }} as tier,
    cast({{ json_text('record', 'marketing_consent') }} as boolean) as has_marketing_consent,
    {{ utc(json_text('record', 'consent_changed_at')) }} as consent_changed_at,
    {{ utc(json_text('record', 'created_at')) }} as joined_at
from latest
