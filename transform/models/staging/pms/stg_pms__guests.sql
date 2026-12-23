with source as (

    select * from {{ source('pms', 'guests') }}

),

-- The raw table holds every version we have seen. Keep the newest.
latest as (

    select * from source
    qualify row_number() over (
        partition by guest_no
        order by updated_at desc, _loaded_at desc
    ) = 1

),

listed as (

    select guest_no from {{ source('pms', 'guests_keys') }}

),

newest_list as (

    -- Guests saved just before the list was made may not be on it, so allow 15 minutes.
    select {{ dbt.dateadd('minute', -15, 'max(_extracted_at)') }} as complete_until
    from {{ source('pms', 'guests_keys') }}

)

select
    latest.guest_no,
    latest.title,
    latest.first_name,
    latest.last_name,
    lower(trim(latest.email)) as email,
    -- Bad emails are marked, not dropped, so the mistake can still be seen.
    coalesce(
        latest.email like '%_@_%._%' and latest.email not like '% %',
        false
    ) as has_valid_email,
    latest.phone,
    latest.address_line,
    latest.town,
    latest.region,
    upper(replace(latest.postcode, ' ', '')) as postcode,
    latest.loyalty_no,
    latest.is_deleted as is_marked_deleted,
    latest.created_at,
    latest.updated_at
from latest
cross join newest_list
left join listed on latest.guest_no = listed.guest_no
-- Leave out guests who were really deleted: old enough to be listed, but not there.
where listed.guest_no is not null
    or newest_list.complete_until is null
    or latest.updated_at >= newest_list.complete_until
