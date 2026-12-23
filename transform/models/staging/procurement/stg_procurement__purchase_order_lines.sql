{{ newest_records('procurement', 'purchase_orders', ['id'], 'updated-at') }},

lines as (

    select
        cast({{ json_text('record', 'id') }} as integer) as order_id,
        order_lines.value as line
    from latest
    {{ json_rows('latest.record', 'order-lines', 'order_lines') }}

)

select
    cast({{ json_text('line', 'order-line-id') }} as integer) as order_line_id,
    order_id,
    cast({{ json_text('line', 'line-no') }} as integer) as line_no,
    {{ json_text('line', 'item') }} as item_name,
    {{ json_text('line', 'unit') }} as unit,
    cast({{ json_text('line', 'quantity') }} as decimal(12, 3)) as quantity,
    cast({{ json_text('line', 'unit-price') }} as decimal(12, 4)) as unit_price
from lines
