{{ newest_records('procurement', 'purchase_orders', ['id'], 'updated-at') }}

select
    cast({{ json_text('record', 'id') }} as integer) as order_id,
    {{ json_text('record', 'supplier-code') }} as supplier_code,
    {{ json_text('record', 'hotel-code') }} as hotel_code,
    {{ json_text('record', 'status') }} as status,
    cast({{ json_text('record', 'ordered-on') }} as date) as ordered_on,
    {{ utc(json_text('record', 'created-at')) }} as created_at,
    {{ utc(json_text('record', 'updated-at')) }} as updated_at
from latest
