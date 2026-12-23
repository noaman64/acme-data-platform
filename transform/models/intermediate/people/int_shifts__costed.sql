with shifts as (

    select * from {{ ref('stg_workforce__shifts') }}
    -- The rota is published ahead. Only count shifts that are over.
    where ends_at < {{ dbt.current_timestamp() }}

),

clock_ins as (

    select * from {{ ref('stg_workforce__clock_ins') }}

),

employees as (

    select * from {{ ref('stg_workforce__employees') }}

),

rates as (

    select
        employee_id,
        hourly_rate,
        valid_from,
        lead(valid_from) over (
            partition by employee_id
            order by valid_from
        ) as valid_to
    from {{ ref('stg_workforce__pay_rates') }}

),

worked as (

    select
        shifts.shift_id,
        shifts.employee_id,
        shifts.hotel_code,
        employees.department,
        {{ uk_date('shifts.starts_at') }} as shift_date,
        shifts.starts_at,
        shifts.ends_at,
        clock_ins.clocked_in_at,
        clock_ins.clocked_out_at,
        clock_ins.clock_in_id is null as is_missed,
        clock_ins.clock_in_id is not null and clock_ins.clocked_out_at is null
            as forgot_to_clock_out,
        -- Someone who forgot to clock out is paid until the shift was due to end.
        cast(
            coalesce(
                {{ dbt.datediff(
                    'clock_ins.clocked_in_at',
                    'coalesce(clock_ins.clocked_out_at, shifts.ends_at)',
                    'minute'
                ) }}, 0
            ) as decimal(12, 2)
        ) / 60 as hours_worked,
        cast({{ dbt.datediff('shifts.starts_at', 'shifts.ends_at', 'minute') }} as decimal(12, 2))
        / 60 as hours_planned
    from shifts
    left join clock_ins on shifts.shift_id = clock_ins.shift_id
    left join employees on shifts.employee_id = employees.employee_id

)

select
    worked.shift_id,
    worked.employee_id,
    worked.hotel_code,
    worked.department,
    worked.shift_date,
    worked.starts_at,
    worked.ends_at,
    worked.clocked_in_at,
    worked.clocked_out_at,
    worked.is_missed,
    worked.forgot_to_clock_out,
    cast(worked.hours_planned as decimal(8, 2)) as hours_planned,
    cast(worked.hours_worked as decimal(8, 2)) as hours_worked,
    rates.hourly_rate,
    {{ money('worked.hours_worked * rates.hourly_rate') }} as cost
from worked
left join rates
    on worked.employee_id = rates.employee_id
    and worked.shift_date >= rates.valid_from
    and (worked.shift_date < rates.valid_to or rates.valid_to is null)
