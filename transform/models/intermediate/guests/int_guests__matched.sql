{# How many times to pass matches along a chain, such as A to B by email and B to C by phone.
   A test fails if this is ever too few. #}
{% set passes = 8 %}

with records as (

    select
        *,
        -- The oldest record names the guest, so the ID stays the same when new ones arrive.
        row_number() over (order by created_at, record_key) as age_rank
    from {{ ref('int_guests__identifiers') }}

),

booked_stays as (

    select distinct
        stays.guest_no,
        bookings.account_id,
        stays.booking_ref
    from {{ ref('int_stays__enriched') }} as stays
    inner join {{ ref('stg_booking__bookings') }} as bookings
        on stays.booking_id = bookings.booking_id

),

-- Two people can have the same name and postcode. If their phone numbers differ, don't guess.
homes as (

    select
        record_key,
        'home|' || lower(first_name) || '|' || lower(last_name) || '|' || postcode as clue
    from records
    where first_name is not null and last_name is not null and postcode is not null
    qualify
        coalesce(
            min(phone) over (partition by lower(first_name), lower(last_name), postcode)
            = max(phone) over (partition by lower(first_name), lower(last_name), postcode),
            true
        )

),

-- Records with the same clue are the same person. Rule 1 is the strongest.
clues as (

    select
        record_key,
        1 as rule,
        'loyalty|' || loyalty_no as clue
    from records
    where loyalty_no is not null

    union all

    -- Couples and families can share an email or a phone, so the initials must agree too.
    -- Names are sometimes mistyped, but hardly ever the first letter.
    select
        record_key,
        2 as rule,
        'email|' || email || '|' || initials as clue
    from records
    where email is not null and initials is not null

    union all

    select
        records.record_key,
        3 as rule,
        'booking|' || booked_stays.booking_ref || '|' || records.initials as clue
    from booked_stays
    inner join records on records.record_key = 'pms|' || cast(booked_stays.guest_no as varchar)
    where records.initials is not null

    union all

    select
        records.record_key,
        3 as rule,
        'booking|' || booked_stays.booking_ref || '|' || records.initials as clue
    from booked_stays
    inner join records on records.record_key = 'booking|' || booked_stays.account_id
    where records.initials is not null

    union all

    select
        record_key,
        4 as rule,
        'phone|' || phone || '|' || initials as clue
    from records
    where phone is not null and initials is not null

    union all

    select
        record_key,
        5 as rule,
        clue
    from homes

    union all

    -- Every record has a clue of its own, so nobody is left out.
    select
        record_key,
        9 as rule,
        'self|' || record_key as clue
    from records

),

pass_0 as (

    select
        clues.record_key,
        clues.rule,
        clues.clue,
        records.age_rank as oldest,
        count(*) over (partition by clues.clue) > 1 as is_shared
    from clues
    inner join records on clues.record_key = records.record_key

),

{% for number in range(1, passes + 1) %}
-- Take the oldest record that shares a clue, then the oldest across all of a record's clues.
by_clue_{{ number }} as (

    select
        record_key,
        rule,
        clue,
        is_shared,
        oldest as previous,
        min(oldest) over (partition by clue) as oldest
    from pass_{{ number - 1 }}

),

pass_{{ number }} as (

    select
        record_key,
        rule,
        clue,
        is_shared,
        previous,
        min(oldest) over (partition by record_key) as oldest
    from by_clue_{{ number }}

),

{% endfor %}
groups as (

    select
        record_key,
        min(oldest) as oldest,
        min(case when is_shared then rule end) as strongest_rule,
        max(case when previous = oldest then 0 else 1 end) = 0 as is_settled
    from pass_{{ passes }}
    group by record_key

)

select
    records.record_key,
    records.source_system,
    records.source_id,
    {{ dbt_utils.generate_surrogate_key(['oldest_records.record_key']) }} as guest_id,
    case groups.strongest_rule
        when 1 then 'loyalty number'
        when 2 then 'email'
        when 3 then 'booking'
        when 4 then 'phone'
        when 5 then 'name and postcode'
        else 'not matched'
    end as matched_by,
    groups.is_settled
from groups
inner join records on groups.record_key = records.record_key
inner join records as oldest_records on groups.oldest = oldest_records.age_rank
