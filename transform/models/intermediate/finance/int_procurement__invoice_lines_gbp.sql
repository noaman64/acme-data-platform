with lines as (

    select * from {{ ref('stg_procurement__invoice_lines') }}

),

invoices as (

    select * from {{ ref('stg_procurement__invoices') }}

),

orders as (

    select * from {{ ref('stg_procurement__purchase_orders') }}

),

order_lines as (

    select * from {{ ref('stg_procurement__purchase_order_lines') }}

),

rates as (

    select * from {{ ref('int_fx_rates__daily_filled') }}

)

select
    lines.invoice_line_id,
    lines.invoice_id,
    invoices.invoice_number,
    lines.order_line_id,
    invoices.order_id,
    orders.hotel_code,
    orders.supplier_code,
    invoices.invoiced_on,
    invoices.status as invoice_status,
    order_lines.item_name,
    order_lines.unit,
    lines.quantity,
    lines.unit_price,
    order_lines.unit_price as agreed_unit_price,
    invoices.currency,
    lines.amount as amount_in_currency,
    rates.gbp_per_unit,
    {{ money('lines.amount * rates.gbp_per_unit') }} as amount_gbp,
    -- What we would have paid at the agreed price.
    {{ money('lines.quantity * order_lines.unit_price * rates.gbp_per_unit') }} as agreed_amount_gbp
from lines
inner join invoices on lines.invoice_id = invoices.invoice_id
left join orders on invoices.order_id = orders.order_id
left join order_lines on lines.order_line_id = order_lines.order_line_id
left join rates
    on
        invoices.invoiced_on = rates.rate_date
        and invoices.currency = rates.currency
