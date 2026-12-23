with lines as (

    select * from {{ ref('stg_epos__check_lines') }}

),

charges as (

    select * from {{ ref('int_folios__charges_classified') }}
    where till_check_ref is not null

),

checks as (

    select
        check_ref,
        min(hotel_code) as hotel_code,
        min(outlet_code) as outlet_code,
        min(trading_day) as trading_day,
        min(opened_at) as opened_at,
        max(closed_at) as closed_at,
        -- The same on every line, so take it once.
        max(covers) as covers,
        min(payment_method) as payment_method,
        max(loyalty_no) as loyalty_no,
        sum(amount) as amount,
        sum(tip_amount) as tip_amount,
        max(loaded_at) as loaded_at
    from lines
    group by check_ref

)

select
    checks.check_ref,
    checks.hotel_code,
    checks.outlet_code,
    checks.trading_day,
    checks.opened_at,
    checks.closed_at,
    checks.covers,
    checks.payment_method,
    checks.loyalty_no,
    {{ money('checks.amount') }} as amount,
    {{ money('checks.tip_amount') }} as tip_amount,
    charges.folio_no,
    charges.stay_no,
    charges.guest_no,
    checks.loaded_at
from checks
left join charges on checks.check_ref = charges.till_check_ref
