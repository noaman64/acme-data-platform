with records as (

    select
        matched.guest_id,
        identifiers.*
    from {{ ref('int_guests__matched') }} as matched
    inner join {{ ref('int_guests__identifiers') }} as identifiers
        on matched.record_key = identifiers.record_key

),

profiles as (

    select
        records.guest_id,
        guests.*
    from records
    inner join {{ ref('stg_pms__guests') }} as guests
        on records.source_system = 'pms' and records.source_id = cast(guests.guest_no as varchar)

),

members as (

    select
        records.guest_id,
        members.*
    from records
    inner join {{ ref('stg_loyalty__members') }} as members
        on records.source_system = 'loyalty' and records.source_id = members.member_no

),

-- People type their own name when they book, so trust that most.
names as (

    select
        guest_id,
        first_name,
        last_name
    from records
    where first_name is not null and last_name is not null
    qualify row_number() over (
        partition by guest_id
        order by
            case source_system when 'booking' then 1 when 'pms' then 2 else 3 end,
            updated_at desc,
            record_key asc
    ) = 1

),

emails as (

    select
        guest_id,
        email
    from records
    where email is not null
    qualify row_number() over (
        partition by guest_id
        order by updated_at desc, record_key asc
    ) = 1

),

phones as (

    select
        guest_id,
        phone
    from records
    where phone is not null
    qualify row_number() over (
        partition by guest_id
        order by updated_at desc, record_key asc
    ) = 1

),

-- Only the front desk checks an address.
homes as (

    select
        guest_id,
        town,
        region,
        postcode
    from profiles
    where region is not null
    qualify row_number() over (
        partition by guest_id
        order by updated_at desc, guest_no desc
    ) = 1

),

-- Only the loyalty app decides consent. If someone has two cards, use their newest choice.
loyalty as (

    select
        guest_id,
        member_no,
        date_of_birth,
        tier,
        has_marketing_consent,
        consent_changed_at
    from members
    qualify row_number() over (
        partition by guest_id
        order by consent_changed_at desc, member_no asc
    ) = 1

),

counts as (

    select
        guest_id,
        count(*) as records,
        count(distinct source_system) as systems,
        min(created_at) as first_seen_at
    from records
    group by guest_id

)

select
    counts.guest_id,
    names.first_name,
    names.last_name,
    emails.email,
    phones.phone,
    homes.town,
    homes.region,
    homes.postcode,
    loyalty.member_no as loyalty_no,
    loyalty.tier as loyalty_tier,
    loyalty.date_of_birth,
    -- Nobody is contacted unless they said yes.
    coalesce(loyalty.has_marketing_consent, false) as has_marketing_consent,
    loyalty.consent_changed_at,
    cast(counts.records as integer) as records,
    cast(counts.systems as integer) as systems,
    counts.first_seen_at
from counts
left join names on counts.guest_id = names.guest_id
left join emails on counts.guest_id = emails.guest_id
left join phones on counts.guest_id = phones.guest_id
left join homes on counts.guest_id = homes.guest_id
left join loyalty on counts.guest_id = loyalty.guest_id
