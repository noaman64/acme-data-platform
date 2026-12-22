{# Takes one value out of a JSON column, as text. Each warehouse writes this
   differently, so Snowflake will get its own version here later. #}
{% macro json_text(column, key) -%}
    {{ return(adapter.dispatch('json_text')(column, key)) }}
{%- endmacro %}

{% macro duckdb__json_text(column, key) -%}
    ({{ column }} ->> '{{ key }}')
{%- endmacro %}
