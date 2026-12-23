{# Reading JSON. Each warehouse writes this differently, so Snowflake will get its own
   version of each macro here later. #}

{# One value, as text. #}
{% macro json_text(column, key) -%}
    {{ return(adapter.dispatch('json_text')(column, key)) }}
{%- endmacro %}

{% macro duckdb__json_text(column, key) -%}
    ({{ column }} ->> '{{ key }}')
{%- endmacro %}

{# One nested object, still as JSON. #}
{% macro json_object(column, key) -%}
    {{ return(adapter.dispatch('json_object')(column, key)) }}
{%- endmacro %}

{% macro duckdb__json_object(column, key) -%}
    ({{ column }} -> '{{ key }}')
{%- endmacro %}

{# A nested list, as one row for each item. #}
{% macro json_rows(column, key) -%}
    {{ return(adapter.dispatch('json_rows')(column, key)) }}
{%- endmacro %}

{% macro duckdb__json_rows(column, key) -%}
    unnest(cast({{ column }} -> '{{ key }}' as json []))
{%- endmacro %}
