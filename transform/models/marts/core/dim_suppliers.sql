select
    supplier_code,
    supplier_name,
    category,
    currency
from {{ ref('stg_procurement__suppliers') }}
