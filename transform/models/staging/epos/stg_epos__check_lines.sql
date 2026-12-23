with source as (

    select * from {{ source('epos', 'check_lines') }}

),

named as (

    select
        {{ json_text('record', 'outlet') }} as outlet_code,
        {{ json_text('record', 'trading_day') }} as trading_day,
        {{ json_text('record', 'check_no') }} as check_no,
        cast({{ json_text('record', 'line_no') }} as integer) as line_no,
        {{ json_text('record', 'opened_at') }} as opened_at,
        {{ json_text('record', 'closed_at') }} as closed_at,
        cast({{ json_text('record', 'covers') }} as integer) as covers,
        {{ json_text('record', 'item_code') }} as item_code,
        {{ json_text('record', 'item') }} as item_name,
        cast({{ json_text('record', 'quantity') }} as integer) as quantity,
        cast({{ json_text('record', 'amount_pence') }} as integer) as amount_pence,
        -- Only in files from 22 December 2026.
        cast({{ json_text('record', 'tip_pence') }} as integer) as tip_pence,
        {{ json_text('record', 'payment') }} as payment_method,
        nullif({{ json_text('record', 'room_no') }}, '') as room_no,
        nullif({{ json_text('record', 'loyalty_no') }}, '') as loyalty_no,
        _loaded_at as loaded_at
    from source

)

select
    -- The front desk writes the same reference on a bill that is charged to a room.
    outlet_code || '-' || replace(trading_day, '-', '') || '-' || check_no as check_ref,
    line_no,
    left(outlet_code, 3) as hotel_code,
    outlet_code,
    -- The tills decide this. A drink sold at 00:30 belongs to the day before.
    cast(trading_day as date) as trading_day,
    {{ uk_time_to_utc('opened_at') }} as opened_at,
    {{ uk_time_to_utc('closed_at') }} as closed_at,
    covers,
    item_code,
    item_name,
    item_code != 'X999' as has_known_item,
    quantity,
    quantity < 0 as is_taken_off,
    {{ money('amount_pence / 100') }} as amount,
    {{ money('tip_pence / 100') }} as tip_amount,
    payment_method,
    room_no,
    loyalty_no,
    loaded_at
from named
