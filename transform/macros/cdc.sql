{# Every change to one of the booking platform's tables, oldest first for each key.
   A delete has no values after it, so it shows the row as it was. #}
{% macro cdc_changes(table, key) %}
with source as (

    select
        {{ json_text('record', 'op') }} as operation,
        cast({{ json_text('record', 'lsn') }} as bigint) as log_position,
        cast({{ json_text('record', 'offset') }} as bigint) as message_number,
        {{ utc(json_text('record', 'committed_at')) }} as changed_at,
        case
            when {{ json_text('record', 'op') }} = 'd' then {{ json_object('record', 'before') }}
            else {{ json_object('record', 'after') }}
        end as details,
        _loaded_at
    from {{ source('booking_cdc', table) }}

),

-- After a restart, Debezium can send a change twice. It has the same place in the log.
changes as (

    select * from source
    qualify row_number() over (
        partition by {{ json_text('details', key) }}, log_position
        order by message_number desc
    ) = 1

)
{% endmacro %}

{# The columns that every table's changes have. #}
{% macro cdc_columns() -%}
    operation,
    operation = 'd' as is_delete,
    log_position,
    changed_at,
    _loaded_at as loaded_at
{%- endmacro %}

{# The rows as they are now: the newest change to each key, without deleted ones. #}
{% macro cdc_current(changes, key) %}
with changes as (

    select * from {{ changes }}

),

latest as (

    select * from changes
    qualify row_number() over (
        partition by {{ key }}
        order by log_position desc
    ) = 1

),

-- If we ever lose our place, Debezium copies every row again. A row that is not in the
-- newest full copy, and has not changed since, was deleted while we were not listening.
newest_copy as (

    select max(log_position) as copied_at
    from changes
    where operation = 'r'

)

select latest.* exclude (operation, is_delete, log_position, changed_at)
from latest
cross join newest_copy
where not latest.is_delete
    and (newest_copy.copied_at is null or latest.log_position >= newest_copy.copied_at)
{% endmacro %}
