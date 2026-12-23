{{ newest_records('procurement', 'invoices', ['id'], 'updated-at') }},

lines as (

    select
        cast({{ json_text('record', 'id') }} as integer) as invoice_id,
        {{ json_rows('record', 'invoice-lines') }} as line
    from latest

)

select
    cast({{ json_text('line', 'id') }} as integer) as invoice_line_id,
    invoice_id,
    cast({{ json_text('line', 'order-line-id') }} as integer) as order_line_id,
    cast({{ json_text('line', 'quantity') }} as decimal(12, 3)) as quantity,
    cast({{ json_text('line', 'unit-price') }} as decimal(12, 4)) as unit_price,
    {{ money(json_text('line', 'amount')) }} as amount
from lines
