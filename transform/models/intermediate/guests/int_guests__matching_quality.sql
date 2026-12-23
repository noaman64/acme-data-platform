{# Compares our matching with the simulator's true answers. A real company could not do this.
   Only in MotherDuck's dev, where "make copy-truth" copies the answers, and in a local copy of dev. #}
{{ config(enabled=target.type == 'duckdb' and target.name in ('dev', 'local')) }}

with matched as (

    select * from {{ ref('int_guests__matched') }}

),

answers as (

    select * from {{ source('truth', 'person_records') }}

),

records as (

    select
        matched.record_key,
        matched.guest_id,
        answers.person_id
    from matched
    inner join answers
        on
            matched.source_system = answers.source_system
            and matched.source_id = answers.source_id

),

-- A group of n records holds n * (n - 1) / 2 pairs that we say, or know, are one person.
our_pairs as (

    select sum(size * (size - 1) / 2) as pairs
    from (
        select count(*) as size from records
        group by guest_id
    ) as sizes

),

true_pairs as (

    select sum(size * (size - 1) / 2) as pairs
    from (
        select count(*) as size from records
        group by person_id
    ) as sizes

),

right_pairs as (

    select sum(size * (size - 1) / 2) as pairs
    from (
        select count(*) as size from records
        group by guest_id, person_id
    ) as sizes

)

select
    cast(right_pairs.pairs as bigint) as right_pairs,
    cast(our_pairs.pairs - right_pairs.pairs as bigint) as wrong_pairs,
    cast(true_pairs.pairs - right_pairs.pairs as bigint) as missed_pairs,
    cast(right_pairs.pairs / our_pairs.pairs as decimal(9, 6)) as pairs_precision,
    cast(right_pairs.pairs / true_pairs.pairs as decimal(9, 6)) as pairs_recall
from our_pairs
cross join true_pairs
cross join right_pairs
