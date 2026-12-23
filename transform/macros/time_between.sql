{# Whole days or minutes from one date or time to another. dbt has its own macro for this,
   but it turns into SQL that is too long to read. #}
{% macro time_between(unit, first, last) -%}
    {{ return(adapter.dispatch('time_between')(unit, first, last)) }}
{%- endmacro %}

{% macro duckdb__time_between(unit, first, last) -%}
    date_diff('{{ unit }}', {{ first }}, {{ last }})
{%- endmacro %}

{% macro snowflake__time_between(unit, first, last) -%}
    datediff('{{ unit }}', {{ first }}, {{ last }})
{%- endmacro %}
