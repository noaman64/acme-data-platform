{# Joining two different people is far worse than missing a match, so the limit is stricter. #}
{{ config(enabled=target.type == 'duckdb' and target.name in ('dev', 'local'), severity='warn') }}

select
    pairs_precision,
    pairs_recall
from {{ ref('int_guests__matching_quality') }}
where
    pairs_precision < 0.999
    or pairs_recall < 0.98
