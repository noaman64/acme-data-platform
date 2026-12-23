with guests as (

    select * from {{ ref('int_guests__golden') }}

),

profile_versions as (

    select
        matched.guest_id,
        history.guest_no,
        history.region,
        history.dbt_valid_from as moved_at,
        lag(history.region) over (
            partition by history.guest_no
            order by history.dbt_valid_from
        ) as previous_region
    from {{ ref('snp_pms__guests') }} as history
    inner join {{ ref('int_guests__matched') }} as matched
        on matched.source_system = 'pms' and matched.source_id = cast(history.guest_no as varchar)
    where history.region is not null

),

-- Leave out versions where something else changed, such as a phone number.
moves as (

    select
        guest_id,
        region,
        moved_at
    from profile_versions
    where previous_region is null or region != previous_region
    qualify row_number() over (
        partition by guest_id, moved_at
        order by guest_no desc
    ) = 1

),

-- A person can have several profiles. Follow the newest news from any of them.
real_moves as (

    select
        guest_id,
        region,
        moved_at
    from moves
    qualify region is distinct from lag(region) over (
        partition by guest_id
        order by moved_at
    )

),

versions as (

    select
        guest_id,
        region,
        moved_at,
        row_number() over (partition by guest_id order by moved_at) as version_number,
        lead(moved_at) over (partition by guest_id order by moved_at) as valid_to
    from real_moves

),

complete as (

    select
        guests.*,
        coalesce(versions.region, 'Unknown') as home_region,
        -- We don't know where they lived before the first version, so use it for everything
        -- earlier too.
        case
            when coalesce(versions.version_number, 1) = 1 then {{ utc("'1900-01-01 00:00:00+00'") }}
            else versions.moved_at
        end as valid_from,
        versions.valid_to
    from guests
    left join versions on guests.guest_id = versions.guest_id

)

select
    {{ dbt_utils.generate_surrogate_key(['guest_id', 'valid_from']) }} as guest_key,
    guest_id,
    {{ hide_personal('first_name') }} as first_name,
    {{ hide_personal('last_name') }} as last_name,
    {{ hide_personal('email') }} as email,
    {{ hide_personal('phone') }} as phone,
    home_region,
    loyalty_tier,
    has_marketing_consent,
    first_seen_at,
    valid_from,
    valid_to,
    valid_to is null as is_current
from complete
