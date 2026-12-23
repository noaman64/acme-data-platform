{# The last value that isn't empty. Put "over (...)" after it. The two warehouses want
   "ignore nulls" in different places. #}
{% macro last_known(column) -%}
    {{ return(adapter.dispatch('last_known')(column)) }}
{%- endmacro %}

{% macro duckdb__last_known(column) -%}
    last_value({{ column }} ignore nulls)
{%- endmacro %}

{% macro snowflake__last_known(column) -%}
    last_value({{ column }}) ignore nulls
{%- endmacro %}
