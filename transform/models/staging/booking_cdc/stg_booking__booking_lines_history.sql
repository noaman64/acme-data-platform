{{ cdc_changes('booking_lines', 'booking_line_id') }}

select
    {{ json_text('details', 'booking_line_id') }} as booking_line_id,
    {{ json_text('details', 'booking_id') }} as booking_id,
    {{ json_text('details', 'room_type') }} as room_type,
    cast({{ json_text('details', 'quantity') }} as integer) as rooms,
    cast({{ json_text('details', 'nights') }} as integer) as nights,
    {{ money(json_text('details', 'nightly_price')) }} as nightly_price,
    {{ money(json_text('details', 'line_amount')) }} as line_amount,
    {{ utc(json_text('details', 'created_at')) }} as created_at,
    {{ utc(json_text('details', 'updated_at')) }} as updated_at,
    {{ cdc_columns() }}
from changes
