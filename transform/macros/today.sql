{# Today's date in the UK. A macro, so that tests can pretend it is another day. #}
{% macro today() -%}
    {{ uk_date(dbt.current_timestamp()) }}
{%- endmacro %}
