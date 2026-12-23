{#
  Compares every final table with the same table in another database, and prints a summary.
  Rows that differ in any column count once on each side.
#}
{% macro compare_tables_with(database) %}
    {% if not execute %}
        {{ return('') }}
    {% endif %}
    {% do print('| Table | Same rows | Only in ' ~ database ~ ' | Only in ' ~ target.database ~ ' | Columns |') %}
    {% do print('|---|---|---|---|---|') %}
    {% for node in graph.nodes.values() | selectattr('resource_type', 'equalto', 'model') | sort(attribute='name') %}
        {% if node.package_name == project_name and node.fqn[1] == 'marts' %}
            {% set ours = adapter.get_relation(node.database, node.schema, node.alias) %}
            {% set theirs = adapter.get_relation(database, node.schema, node.alias) %}
            {% if ours is none or theirs is none %}
                {% do print('| ' ~ node.name ~ ' | | | | only exists in ' ~ (database if ours is none else target.database) ~ ' |') %}
            {% else %}
                {% set our_columns = adapter.get_columns_in_relation(ours) | map(attribute='name') | list %}
                {% set their_columns = adapter.get_columns_in_relation(theirs) | map(attribute='name') | list %}
                {% set added = our_columns | reject('in', their_columns) | list %}
                {% set removed = their_columns | reject('in', our_columns) | list %}
                {% set counts = run_query(
                    'select coalesce(sum(case when in_a and in_b then n end), 0),'
                    ~ ' coalesce(sum(case when in_a and not in_b then n end), 0),'
                    ~ ' coalesce(sum(case when in_b and not in_a then n end), 0) from ('
                    ~ 'select in_a, in_b, "count" as n from ('
                    ~ audit_helper.compare_relations(theirs, ours, exclude_columns=removed)
                    ~ ') as summary) as counts'
                ).rows[0] %}
                {% do print('| ' ~ node.name ~ ' | ' ~ counts[0] ~ ' | ' ~ counts[1] ~ ' | ' ~ counts[2] ~ ' | '
                    ~ ('added ' ~ added | join(', ') ~ ' ' if added else '')
                    ~ ('removed ' ~ removed | join(', ') if removed else '') ~ ' |') %}
            {% endif %}
        {% endif %}
    {% endfor %}
{% endmacro %}
