{# Snowflake only: label every query with the environment and model, so that we can see what
   each one costs. dbt calls this before each model, and puts the old label back after it. #}
{% macro set_query_tag() -%}
    {%- set old_tag = get_current_query_tag() -%}
    {%- set tag = {'app': 'dbt', 'env': target.name, 'model': model.name} -%}
    {%- do run_query("alter session set query_tag = '" ~ tojson(tag) ~ "'") -%}
    {{ return(old_tag) }}
{%- endmacro %}
