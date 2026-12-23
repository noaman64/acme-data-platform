with charges as (

    select * from {{ ref('stg_pms__folio_charges') }}

),

folios as (

    select * from {{ ref('stg_pms__folios') }}

),

stays as (

    select * from {{ ref('int_stays__enriched') }}

)

select
    charges.charge_no,
    charges.folio_no,
    folios.stay_no,
    stays.hotel_code,
    stays.guest_no,
    charges.business_date,
    -- The money behind a mistyped code is real, so work out what it was for.
    case
        when charges.charge_type != 'unknown' then charges.charge_type
        when charges.till_check_ref is not null then 'food and drink'
        when stays.status = 'cancelled' then 'cancellation fee'
        when stays.status = 'no show' then 'no show fee'
        else 'room'
    end as charge_type,
    charges.charge_type = 'unknown' as had_unknown_code,
    charges.quantity,
    charges.amount,
    charges.till_check_ref
from charges
inner join folios on charges.folio_no = folios.folio_no
inner join stays on folios.stay_no = stays.stay_no
