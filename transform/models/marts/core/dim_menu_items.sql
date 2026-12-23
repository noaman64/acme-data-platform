with lines as (

    select * from {{ ref('stg_epos__check_lines') }}

),

named as (

    select
        item_code,
        item_name,
        count(*) as times_sold,
        min(trading_day) as first_sold_on,
        max(trading_day) as last_sold_on
    from lines
    group by item_code, item_name

),

-- If an item is renamed, use its newest name.
latest as (

    select
        item_code,
        item_name,
        min(first_sold_on) over (partition by item_code) as first_sold_on,
        last_sold_on
    from named
    qualify row_number() over (
        partition by item_code
        order by last_sold_on desc, times_sold desc, item_name asc
    ) = 1

)

select
    item_code,
    case when item_code = 'X999' then 'Unknown item' else item_name end as item_name,
    case
        when item_code like 'F%' then 'food'
        when item_code like 'D%' then 'drink'
        else 'other'
    end as item_category,
    first_sold_on,
    last_sold_on
from latest
