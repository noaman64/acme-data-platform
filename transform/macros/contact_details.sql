{# A UK phone number in international form, such as +447199000048, however it was typed.
   Empty if it doesn't have the right number of digits. #}
{% macro clean_phone(column) -%}
    {%- set digits = "regexp_replace(" ~ column ~ ", '[^0-9]', '', 'g')" -%}
    case
        when {{ digits }} like '440%' and length({{ digits }}) = 13
            then '+44' || substr({{ digits }}, 4)
        when {{ digits }} like '44%' and length({{ digits }}) = 12
            then '+' || {{ digits }}
        when {{ digits }} like '0%' and length({{ digits }}) = 11
            then '+44' || substr({{ digits }}, 2)
    end
{%- endmacro %}

{# The email, or empty if it doesn't look like one. #}
{% macro valid_email(column) -%}
    case when {{ column }} like '%_@_%._%' and {{ column }} not like '% %' then {{ column }} end
{%- endmacro %}
