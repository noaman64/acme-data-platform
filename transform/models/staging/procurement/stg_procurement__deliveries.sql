{{ newest_records('procurement', 'purchase_orders', ['id'], 'updated-at') }},

lines as (

    select order_lines.value as line
    from latest
    {{ json_rows('latest.record', 'order-lines', 'order_lines') }}

),

receipts as (

    select receipts.value as receipt
    from lines
    {{ json_rows('lines.line', 'receipts', 'receipts') }}

)

select
    cast({{ json_text('receipt', 'id') }} as integer) as delivery_id,
    cast({{ json_text('receipt', 'order-line-id') }} as integer) as order_line_id,
    cast({{ json_text('receipt', 'quantity') }} as decimal(12, 3)) as quantity,
    cast({{ json_text('receipt', 'delivered-on') }} as date) as delivered_on
from receipts
