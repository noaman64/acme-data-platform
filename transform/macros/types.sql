{# Short names for the types we use, so that every model stores them the same way. #}

{% macro money(expression) -%}
    cast({{ expression }} as decimal(12, 2))
{%- endmacro %}

{% macro utc(expression) -%}
    cast({{ expression }} as timestamp with time zone)
{%- endmacro %}

{# UK local time to UTC. When the clocks go back, one hour happens twice and the text can't
   say which one it was. #}
{% macro uk_time_to_utc(expression) -%}
    {{ return(adapter.dispatch('uk_time_to_utc')(expression)) }}
{%- endmacro %}

{% macro duckdb__uk_time_to_utc(expression) -%}
    (cast({{ expression }} as timestamp) at time zone 'Europe/London')
{%- endmacro %}

{# Debezium writes dates like 2027-01-15Z. #}
{% macro cdc_date(column, key) -%}
    cast(left({{ json_text(column, key) }}, 10) as date)
{%- endmacro %}
