{# Reading JSON. Each warehouse writes this differently, so there is a version for each.
   In Snowflake, the column is a VARIANT, and names inside it are case-sensitive. #}

{# One value, as text. #}
{% macro json_text(column, key) -%}
    {{ return(adapter.dispatch('json_text')(column, key)) }}
{%- endmacro %}

{% macro duckdb__json_text(column, key) -%}
    ({{ column }} ->> '{{ key }}')
{%- endmacro %}

{% macro snowflake__json_text(column, key) -%}
    cast({{ column }}['{{ key }}'] as varchar)
{%- endmacro %}

{# One nested object, still as JSON. #}
{% macro json_object(column, key) -%}
    {{ return(adapter.dispatch('json_object')(column, key)) }}
{%- endmacro %}

{% macro duckdb__json_object(column, key) -%}
    ({{ column }} -> '{{ key }}')
{%- endmacro %}

{% macro snowflake__json_object(column, key) -%}
    {{ column }}['{{ key }}']
{%- endmacro %}

{# A nested list, as one row for each item. Goes after the table in "from", because Snowflake
   can't do this in "select". The item is then in the column <name>.value. #}
{% macro json_rows(column, key, name) -%}
    {{ return(adapter.dispatch('json_rows')(column, key, name)) }}
{%- endmacro %}

{% macro duckdb__json_rows(column, key, name) -%}
    cross join unnest(cast({{ column }} -> '{{ key }}' as json [])) as {{ name }} (value)
{%- endmacro %}

{% macro snowflake__json_rows(column, key, name) -%}
    cross join lateral flatten(input => {{ column }}['{{ key }}']) as {{ name }}
{%- endmacro %}
