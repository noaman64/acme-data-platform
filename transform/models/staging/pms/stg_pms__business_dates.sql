with source as (

    select * from {{ source('pms', 'business_dates') }}

),

latest as (

    select * from source
    qualify row_number() over (
        partition by hotel_code
        order by updated_at desc, _loaded_at desc
    ) = 1

)

select
    hotel_code,
    business_date,
    updated_at
from latest
