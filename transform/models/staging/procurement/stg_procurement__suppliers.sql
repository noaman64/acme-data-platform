{{ newest_copy('procurement', 'suppliers') }}

select
    {{ json_text('record', 'supplier-code') }} as supplier_code,
    {{ json_text('record', 'name') }} as supplier_name,
    {{ json_text('record', 'category') }} as category,
    {{ json_text('record', 'currency') }} as currency,
    {{ utc(json_text('record', 'created-at')) }} as created_at,
    {{ utc(json_text('record', 'updated-at')) }} as updated_at
from latest
