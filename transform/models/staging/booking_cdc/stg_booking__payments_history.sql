{{ cdc_changes('payments', 'payment_id') }}

select
    {{ json_text('details', 'payment_id') }} as payment_id,
    {{ json_text('details', 'booking_id') }} as booking_id,
    {{ json_text('details', 'kind') }} as payment_kind,
    {{ json_text('details', 'method') }} as payment_method,
    {{ json_text('details', 'status') }} as status,
    {{ money(json_text('details', 'amount')) }} as amount,
    {{ utc(json_text('details', 'created_at')) }} as created_at,
    {{ utc(json_text('details', 'updated_at')) }} as updated_at,
    {{ cdc_columns() }}
from changes
