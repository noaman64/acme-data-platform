{# The newest version of each JSON record. The raw table can hold a record many times. #}
{% macro newest_records(source_name, table, keys, updated_at=none) %}
with source as (

    select * from {{ source(source_name, table) }}

),

latest as (

    select * from source
    qualify row_number() over (
        partition by {% for key in keys %}{{ json_text('record', key) }}{{ ', ' if not loop.last }}{% endfor %}
        order by
            {% if updated_at -%}
            {{ utc(json_text('record', updated_at)) }} desc,
            {% endif -%}
            _extracted_at desc
    ) = 1

)
{% endmacro %}

{# For lists that are collected whole each time: only the newest copy counts, so records
   that are no longer in it disappear. #}
{% macro newest_copy(source_name, table) %}
with source as (

    select * from {{ source(source_name, table) }}

),

latest as (

    select * from source
    where _extracted_at = (select max(source._extracted_at) from source)

)
{% endmacro %}
