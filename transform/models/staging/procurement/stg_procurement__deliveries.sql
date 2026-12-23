{{ newest_records('procurement', 'purchase_orders', ['id'], 'updated-at') }},

lines as (

    select {{ json_rows('record', 'order-lines') }} as line
    from latest

),

receipts as (

    select {{ json_rows('line', 'receipts') }} as receipt
    from lines

)

select
    cast({{ json_text('receipt', 'id') }} as integer) as delivery_id,
    cast({{ json_text('receipt', 'order-line-id') }} as integer) as order_line_id,
    cast({{ json_text('receipt', 'quantity') }} as decimal(12, 3)) as quantity,
    cast({{ json_text('receipt', 'delivered-on') }} as date) as delivered_on
from receipts
