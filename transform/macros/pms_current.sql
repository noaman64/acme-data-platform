{# The front desk's rows as they are now. The raw table holds every version we have seen.
   Rows that were really deleted are only noticed when the weekly list of IDs is made. #}
{% macro pms_current(table, key) %}
with source as (

    select * from {{ source('pms', table) }}

),

latest as (

    select * from source
    qualify row_number() over (
        partition by {{ key }}
        order by updated_at desc, _loaded_at desc
    ) = 1

),

listed as (

    select distinct {{ key }} from {{ source('pms', table ~ '_keys') }}

),

newest_list as (

    -- Rows saved just before the list was made may not be on it, so allow 15 minutes.
    select {{ dbt.dateadd('minute', -15, 'max(_extracted_at)') }} as complete_until
    from {{ source('pms', table ~ '_keys') }}

),

current_rows as (

    select latest.*
    from latest
    cross join newest_list
    left join listed on latest.{{ key }} = listed.{{ key }}
    -- Leave out rows that are old enough to be listed, but are not there.
    where listed.{{ key }} is not null
        or newest_list.complete_until is null
        or latest.updated_at >= newest_list.complete_until

)
{% endmacro %}
