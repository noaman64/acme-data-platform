{{ pms_current('folio_charges', 'charge_no') }},

codes as (

    select * from {{ ref('pms_codes') }}
    where code_set = 'charge_code'

)

select
    current_rows.charge_no,
    current_rows.folio_no,
    current_rows.business_date,
    current_rows.charge_code,
    -- A code we don't know is marked, not dropped, because the money is still real.
    coalesce(codes.meaning, 'unknown') as charge_type,
    current_rows.description,
    -- Some quantities were typed with a minus sign, although the amount is right.
    abs(current_rows.quantity) as quantity,
    current_rows.quantity < 0 and current_rows.amount > 0 as had_wrong_sign,
    {{ money('current_rows.amount') }} as amount,
    current_rows.till_check_ref,
    current_rows.created_at,
    current_rows.updated_at
from current_rows
left join codes on current_rows.charge_code = codes.code
