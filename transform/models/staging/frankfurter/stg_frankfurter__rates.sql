with source as (

    select * from {{ source('frankfurter', 'rates') }}

)

select
    cast({{ json_text('record', 'date') }} as date) as rate_date,
    {{ json_text('record', 'base') }} as base_currency,
    {{ json_text('record', 'quote') }} as quote_currency,
    -- An exact decimal. A floating-point number can't hold values like 0.1 exactly.
    cast({{ json_text('record', 'rate') }} as decimal(18, 6)) as rate,
    _loaded_at as loaded_at
from source
