{{ newest_records('procurement', 'invoices', ['id'], 'updated-at') }}

select
    cast({{ json_text('record', 'id') }} as integer) as invoice_id,
    {{ json_text('record', 'invoice-number') }} as invoice_number,
    cast({{ json_text('record', 'order-id') }} as integer) as order_id,
    {{ json_text('record', 'status') }} as status,
    {{ json_text('record', 'currency') }} as currency,
    cast({{ json_text('record', 'invoiced-on') }} as date) as invoiced_on,
    {{ money(json_text('record', 'total-amount')) }} as total_amount,
    {{ utc(json_text('record', 'created-at')) }} as created_at,
    {{ utc(json_text('record', 'updated-at')) }} as updated_at
from latest
