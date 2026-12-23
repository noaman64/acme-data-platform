-- Nothing may be lost or counted twice on the way to the daily profit and loss.
with pnl as (

    select
        sum(room_revenue) as room_revenue,
        sum(package_food_revenue) as package_food_revenue,
        sum(outlet_revenue) as outlet_revenue,
        sum(labour_cost) as labour_cost,
        sum(purchasing_cost) as purchasing_cost,
        max(business_date) as last_day
    from {{ ref('fct_daily_hotel_pnl') }}

),

facts as (

    select
        (
            select sum(nights.room_amount) from {{ ref('fct_room_nights') }} as nights
            where nights.business_date <= (select pnl.last_day from pnl)
        ) as room_revenue,
        (
            select sum(nights.package_food_amount) from {{ ref('fct_room_nights') }} as nights
            where nights.business_date <= (select pnl.last_day from pnl)
        ) as package_food_revenue,
        (
            select sum(lines.amount) from {{ ref('fct_epos_check_lines') }} as lines
            where lines.trading_day <= (select pnl.last_day from pnl)
        ) as outlet_revenue,
        (
            select sum(shifts.cost) from {{ ref('fct_shifts') }} as shifts
            where shifts.shift_date <= (select pnl.last_day from pnl)
        ) as labour_cost,
        (
            select sum(invoices.amount_gbp) from {{ ref('fct_invoice_lines') }} as invoices
            where invoices.invoiced_on <= (select pnl.last_day from pnl)
        ) as purchasing_cost

)

select
    pnl.*,
    facts.*
from pnl
cross join facts
where
    pnl.room_revenue != facts.room_revenue
    or pnl.package_food_revenue != facts.package_food_revenue
    or pnl.outlet_revenue != facts.outlet_revenue
    or pnl.labour_cost != facts.labour_cost
    or pnl.purchasing_cost != facts.purchasing_cost
