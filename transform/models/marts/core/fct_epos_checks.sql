with checks as (

    select * from {{ ref('int_epos__checks_attributed') }}

),

matched as (

    select * from {{ ref('int_guests__matched') }}

),

versions as (

    select * from {{ ref('dim_guests') }}

),

with_guest as (

    select
        checks.*,
        -- The hotel guest it was charged to. Otherwise, whoever showed a loyalty card.
        coalesce(profiles.guest_id, members.guest_id) as guest_id
    from checks
    left join matched as profiles
        on profiles.source_system = 'pms' and cast(checks.guest_no as varchar) = profiles.source_id
    left join matched as members
        on members.source_system = 'loyalty' and checks.loyalty_no = members.source_id

)

select
    with_guest.check_ref,
    with_guest.hotel_code,
    with_guest.outlet_code,
    with_guest.trading_day,
    versions.guest_key,
    with_guest.stay_no,
    with_guest.payment_method,
    with_guest.covers,
    with_guest.amount,
    with_guest.tip_amount,
    with_guest.opened_at,
    with_guest.closed_at
from with_guest
left join versions
    on
        with_guest.guest_id = versions.guest_id
        and with_guest.opened_at >= versions.valid_from
        and (with_guest.opened_at < versions.valid_to or versions.valid_to is null)
