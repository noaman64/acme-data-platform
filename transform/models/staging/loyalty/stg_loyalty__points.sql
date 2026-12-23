{{ newest_copy('loyalty', 'points') }}

select
    cast({{ json_text('record', 'points_id') }} as integer) as points_id,
    {{ json_text('record', 'member_no') }} as member_no,
    cast({{ json_text('record', 'points') }} as integer) as points,
    {{ json_text('record', 'reason') }} as reason,
    {{ json_text('record', 'reference') }} as reference,
    {{ utc(json_text('record', 'created_at')) }} as created_at
from latest
