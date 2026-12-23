with rates as (

    select * from {{ ref('stg_frankfurter__rates') }}

),

days as (

    select cast(date_day as date) as rate_date
    from {{ ref('int_dates') }}
    where
        date_day <= current_date
        and date_day >= (select min(rates.rate_date) from rates)

),

currencies as (

    select distinct quote_currency as currency from rates

),

every_day as (

    select
        days.rate_date,
        currencies.currency,
        rates.rate as published_rate,
        case when rates.rate is not null then days.rate_date end as published_on
    from days
    cross join currencies
    left join rates
        on
            days.rate_date = rates.rate_date
            and currencies.currency = rates.quote_currency

),

-- Nothing is published at weekends and on holidays, so use the last rate there was.
filled as (

    select
        rate_date,
        currency,
        last_value(published_rate ignore nulls) over (
            partition by currency
            order by rate_date
            rows between unbounded preceding and current row
        ) as units_per_gbp,
        max(published_on) over (
            partition by currency
            order by rate_date
            rows between unbounded preceding and current row
        ) as published_on
    from every_day

)

select
    rate_date,
    currency,
    units_per_gbp,
    cast(1 / units_per_gbp as decimal(18, 6)) as gbp_per_unit,
    published_on,
    published_on < rate_date as is_carried_forward
from filled
where units_per_gbp is not null

union all

-- Pounds too, so that every amount can be converted in the same way.
select
    rate_date,
    'GBP' as currency,
    cast(1 as decimal(18, 6)) as units_per_gbp,
    cast(1 as decimal(18, 6)) as gbp_per_unit,
    rate_date as published_on,
    false as is_carried_forward
from days
