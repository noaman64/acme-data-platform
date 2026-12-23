select
    invoice_line_id,
    invoice_id,
    invoice_number,
    order_id,
    hotel_code,
    supplier_code,
    invoiced_on,
    invoice_status,
    item_name,
    unit,
    quantity,
    currency,
    amount_in_currency,
    amount_gbp,
    agreed_amount_gbp,
    cast(amount_gbp - agreed_amount_gbp as decimal(12, 2)) as overcharged_gbp
from {{ ref('int_procurement__invoice_lines_gbp') }}
