with rates as (

    select * from {{ ref('stg_frankfurter__rates') }}

),

with_previous as (

    select
        rate_date,
        quote_currency,
        rate,
        lag(rate) over (
            partition by quote_currency
            order by rate_date
        ) as previous_rate
    from rates

)

select
    rate_date,
    quote_currency as currency,
    rate as units_per_gbp,
    cast(1 / rate as decimal(18, 6)) as gbp_per_unit,
    cast(100 * (rate - previous_rate) / previous_rate as decimal(9, 4)) as change_percent
from with_previous
