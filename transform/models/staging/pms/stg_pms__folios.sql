{{ pms_current('folios', 'folio_no') }},

codes as (

    select * from {{ ref('pms_codes') }}
    where code_set = 'folio_status'

)

select
    current_rows.folio_no,
    current_rows.stay_no,
    codes.meaning as status,
    {{ money('current_rows.total_amount') }} as total_amount,
    current_rows.settled_at,
    current_rows.created_at,
    current_rows.updated_at
from current_rows
left join codes on current_rows.status = codes.code
