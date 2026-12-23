-- A negative quantity takes an item off a bill, so a whole bill can never come to less than
-- nothing. Whole bills are checked, not items, because an item that was first entered under an
-- unknown code is taken off under its real one.
-- This depends on staging alone, so when it fails, the final till tables are not rebuilt.
-- Only recent days are checked, to save the warehouse's daily allowance.
select
    check_ref,
    sum(quantity) as quantity,
    sum(amount) as amount
from {{ ref('stg_epos__check_lines') }}
where trading_day >= {{ today() }} - 14
group by check_ref
having sum(quantity) < 0 or sum(amount) < 0
