{{ cdc_changes('accounts', 'account_id') }}

select
    {{ json_text('details', 'account_id') }} as account_id,
    lower(trim({{ json_text('details', 'email') }})) as email,
    {{ json_text('details', 'phone') }} as phone,
    {{ json_text('details', 'first_name') }} as first_name,
    {{ json_text('details', 'last_name') }} as last_name,
    upper(replace({{ json_text('details', 'postcode') }}, ' ', '')) as postcode,
    {{ utc(json_text('details', 'created_at')) }} as created_at,
    {{ utc(json_text('details', 'updated_at')) }} as updated_at,
    {{ cdc_columns() }}
from changes
