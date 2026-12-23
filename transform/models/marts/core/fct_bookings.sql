-- depends_on: {{ ref('stg_booking__bookings') }}
{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='booking_id',
        on_schema_change='append_new_columns',
        post_hook="
            {% if is_incremental() %}
            delete from {{ this }}
            where booking_id not in (select booking_id from {{ ref('stg_booking__bookings') }})
            {% endif %}
        "
    )
}}

with bookings as (

    select * from {{ ref('int_bookings__enriched') }}

),

guests as (

    select * from {{ ref('int_guests__matched') }}
    where source_system = 'booking'

),

versions as (

    select * from {{ ref('dim_guests') }}

),

final as (

    select
        bookings.booking_id,
        bookings.booking_ref,
        -- The guest as they were when they booked, not as they are now.
        versions.guest_key,
        bookings.hotel_code,
        {{ uk_date('bookings.booked_at') }} as booked_on,
        bookings.arrival_date,
        bookings.departure_date,
        bookings.status,
        bookings.channel,
        bookings.package_code,
        cast(bookings.nights as integer) as nights,
        cast(bookings.rooms as integer) as rooms,
        cast(bookings.room_nights as integer) as room_nights,
        bookings.room_amount,
        bookings.package_food_amount,
        bookings.total_amount,
        bookings.paid_amount,
        bookings.refunded_amount,
        bookings.cancellation_fee,
        bookings.booked_at,
        bookings.cancelled_at,
        bookings.updated_at,
        bookings.loaded_at
    from bookings
    inner join guests on bookings.account_id = guests.source_id
    inner join versions
        on
            guests.guest_id = versions.guest_id
            and bookings.booked_at >= versions.valid_from
            and (bookings.booked_at < versions.valid_to or versions.valid_to is null)

)

select
    final.*,
    cast({{ time_between('day', 'final.booked_on', 'final.arrival_date') }} as integer)
        as days_ahead
from final
{% if is_incremental() %}
left join {{ this }} as saved on final.booking_id = saved.booking_id
where
    -- Look back a few days, so a change that was loaded late is never missed.
    final.loaded_at >= (
        select {{ dbt.dateadd('day', -3, 'max(existing.loaded_at)') }} from {{ this }} as existing
    )
    -- Also when we have since learnt more about who the guest is.
    or saved.guest_key is distinct from final.guest_key
{% endif %}
