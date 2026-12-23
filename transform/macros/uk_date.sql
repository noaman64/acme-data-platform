{# The UK calendar date of a UTC time. #}
{% macro uk_date(expression) -%}
    {{ return(adapter.dispatch('uk_date')(expression)) }}
{%- endmacro %}

{% macro duckdb__uk_date(expression) -%}
    cast(({{ expression }}) at time zone 'Europe/London' as date)
{%- endmacro %}

{% macro snowflake__uk_date(expression) -%}
    cast(convert_timezone('Europe/London', {{ expression }}) as date)
{%- endmacro %}
