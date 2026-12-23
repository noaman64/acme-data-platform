{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key=['hotel_code', 'trading_day'],
        on_schema_change='append_new_columns'
    )
}}

select
    check_ref,
    line_no,
    hotel_code,
    outlet_code,
    trading_day,
    item_code,
    quantity,
    is_taken_off,
    amount,
    payment_method,
    loaded_at
from {{ ref('stg_epos__check_lines') }}
{% if is_incremental() %}
-- A file holds a hotel's whole day, so days are replaced whole. It goes by when a file was
-- loaded, not by its trading day, so files that arrive days late are included.
where loaded_at > (
    select {{ dbt.dateadd('day', -3, 'max(existing.loaded_at)') }} from {{ this }} as existing
)
{% endif %}
