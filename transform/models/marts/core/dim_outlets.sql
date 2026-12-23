select
    outlet_code,
    hotel_code,
    outlet_name,
    outlet_kind,
    has_outdoor_seating
from {{ ref('outlets') }}
