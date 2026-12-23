select
    room_type,
    room_type_name,
    sort_order
from {{ ref('room_types') }}
