{{ pms_current('guests', 'guest_no') }}

select
    guest_no,
    title,
    first_name,
    last_name,
    lower(trim(email)) as email,
    -- Bad emails are marked, not dropped, so the mistake can still be seen.
    coalesce(email like '%_@_%._%' and email not like '% %', false) as has_valid_email,
    phone,
    address_line,
    town,
    region,
    upper(replace(postcode, ' ', '')) as postcode,
    loyalty_no,
    is_deleted as is_marked_deleted,
    created_at,
    updated_at
from current_rows
