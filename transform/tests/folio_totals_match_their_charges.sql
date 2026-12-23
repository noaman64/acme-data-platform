-- The front desk's own total for a bill must equal its lines.
with charges as (

    select
        folio_no,
        sum(amount) as charged
    from {{ ref('stg_pms__folio_charges') }}
    group by folio_no

)

select
    folios.folio_no,
    folios.total_amount,
    charges.charged
from {{ ref('stg_pms__folios') }} as folios
left join charges on folios.folio_no = charges.folio_no
where folios.total_amount != coalesce(charges.charged, 0)
