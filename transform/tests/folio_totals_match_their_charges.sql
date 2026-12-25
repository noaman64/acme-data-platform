-- The front desk's own total for a bill must equal its lines.
--
-- Changes are loaded an hour at a time. If a bill gets a line at 10:58 and changes again at
-- 11:01, the 11:00 load has the line, but the bill's new total only comes at 12:00. So a bill
-- is left out while its newest line is newer than our copy of the bill, and is among the last
-- two hours of data. After that it has to match.
with charges as (

    select
        folio_no,
        sum(amount) as charged,
        max(updated_at) as newest_line_at
    from {{ ref('stg_pms__folio_charges') }}
    group by folio_no

),

loaded as (

    select {{ dbt.dateadd('hour', -2, 'max(newest_line_at)') }} as may_be_arriving_from
    from charges

)

select
    folios.folio_no,
    folios.total_amount,
    charges.charged
from {{ ref('stg_pms__folios') }} as folios
cross join loaded
left join charges on folios.folio_no = charges.folio_no
where
    folios.total_amount != coalesce(charges.charged, 0)
    and not coalesce(
        charges.newest_line_at > folios.updated_at
        and charges.newest_line_at >= loaded.may_be_arriving_from,
        false
    )
