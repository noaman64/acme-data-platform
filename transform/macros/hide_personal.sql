{# Personal details are only shown in prod. Elsewhere they become a code: the same person
   always gets the same one, so tables still join, but nobody can read who it is. #}
{% macro hide_personal(column) -%}
    {%- if target.name == 'prod' -%}
        {{ column }}
    {%- else -%}
        case when {{ column }} is not null then 'hidden-' || left(md5({{ column }}), 10) end
    {%- endif -%}
{%- endmacro %}
