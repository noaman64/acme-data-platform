{#
    Checks that none of these columns is ever empty. It reads the table once, where a not_null
    test on each column would read it once per column. MotherDuck charges at least a second for
    every query, and that was most of the cost of a full run.

    A failure has one row for each column with gaps, and how many rows are empty.
#}
{% test never_empty(model, columns) %}

with counts as (
    select
        count(*) as all_rows
        {%- for column in columns %},
        count({{ column }}) as filled_{{ loop.index }}
        {%- endfor %}
    from {{ model }}
)

{% for column in columns %}
{%- if not loop.first %}
union all
{% endif -%}
select
    '{{ column }}' as column_name,
    all_rows - filled_{{ loop.index }} as empty_rows
from counts
where all_rows > filled_{{ loop.index }}
{%- endfor %}

{% endtest %}
