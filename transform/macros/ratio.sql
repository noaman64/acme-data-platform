{# One number divided by another. Empty, not an error, when there is nothing to divide by. #}
{% macro ratio(top, bottom, digits=2) -%}
    cast({{ top }} / nullif({{ bottom }}, 0) as decimal(12, {{ digits }}))
{%- endmacro %}
