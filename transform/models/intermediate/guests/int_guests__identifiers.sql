with accounts as (

    select * from {{ ref('stg_booking__accounts') }}

),

profiles as (

    select * from {{ ref('stg_pms__guests') }}

),

members as (

    select * from {{ ref('stg_loyalty__members') }}

),

combined as (

    select
        'booking' as source_system,
        account_id as source_id,
        first_name,
        last_name,
        email,
        phone,
        postcode,
        cast(null as varchar) as loyalty_no,
        created_at,
        updated_at
    from accounts

    union all

    select
        'pms' as source_system,
        cast(guest_no as varchar) as source_id,
        first_name,
        last_name,
        email,
        phone,
        postcode,
        loyalty_no,
        created_at,
        updated_at
    from profiles

    union all

    select
        'loyalty' as source_system,
        member_no as source_id,
        -- The app has one box for the whole name. Everything after the first space is the surname.
        split_part(full_name, ' ', 1) as first_name,
        substr(full_name, length(split_part(full_name, ' ', 1)) + 2) as last_name,
        email,
        phone,
        postcode,
        member_no as loyalty_no,
        joined_at as created_at,
        consent_changed_at as updated_at
    from members

)

select
    source_system || '|' || source_id as record_key,
    source_system,
    source_id,
    first_name,
    last_name,
    lower(left(first_name, 1) || left(last_name, 1)) as initials,
    {{ valid_email('email') }} as email,
    {{ clean_phone('phone') }} as phone,
    postcode,
    loyalty_no,
    created_at,
    updated_at
from combined
