{# The day of the week as a number. 1 is Monday and 7 is Sunday. #}
{% macro day_of_week(expression) -%}
    {{ return(adapter.dispatch('day_of_week')(expression)) }}
{%- endmacro %}

{% macro duckdb__day_of_week(expression) -%}
    extract(isodow from {{ expression }})
{%- endmacro %}

{% macro snowflake__day_of_week(expression) -%}
    extract(dayofweekiso from {{ expression }})
{%- endmacro %}
