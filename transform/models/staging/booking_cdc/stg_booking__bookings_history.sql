{{ cdc_changes('bookings', 'booking_id') }}

select
    {{ json_text('details', 'booking_id') }} as booking_id,
    {{ json_text('details', 'booking_ref') }} as booking_ref,
    {{ json_text('details', 'account_id') }} as account_id,
    {{ json_text('details', 'hotel_code') }} as hotel_code,
    {{ json_text('details', 'status') }} as status,
    {{ json_text('details', 'channel') }} as channel,
    {{ json_text('details', 'package_code') }} as package_code,
    {{ json_text('details', 'group_ref') }} as group_ref,
    {{ cdc_date('details', 'arrival_date') }} as arrival_date,
    {{ cdc_date('details', 'departure_date') }} as departure_date,
    cast({{ json_text('details', 'adults') }} as integer) as adults,
    cast({{ json_text('details', 'children') }} as integer) as children,
    {{ money(json_text('details', 'total_amount')) }} as total_amount,
    {{ json_text('details', 'currency') }} as currency,
    {{ utc(json_text('details', 'cancelled_at')) }} as cancelled_at,
    {{ money(json_text('details', 'cancellation_fee')) }} as cancellation_fee,
    {{ utc(json_text('details', 'created_at')) }} as booked_at,
    {{ utc(json_text('details', 'updated_at')) }} as updated_at,
    {{ cdc_columns() }}
from changes
