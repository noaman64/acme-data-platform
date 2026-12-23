{{ newest_records('open_meteo', 'daily_weather', ['hotel_code', 'date']) }}

select
    {{ json_text('record', 'hotel_code') }} as hotel_code,
    cast({{ json_text('record', 'date') }} as date) as weather_date,
    cast({{ json_text('record', 'weather_code') }} as integer) as weather_code,
    cast({{ json_text('record', 'temperature_2m_max') }} as decimal(5, 1)) as max_temperature_c,
    cast({{ json_text('record', 'temperature_2m_min') }} as decimal(5, 1)) as min_temperature_c,
    cast({{ json_text('record', 'precipitation_sum') }} as decimal(7, 2)) as rain_and_snow_mm,
    cast({{ json_text('record', 'snowfall_sum') }} as decimal(7, 2)) as snow_cm,
    cast(cast({{ json_text('record', 'sunshine_duration') }} as double) / 3600 as decimal(4, 1))
        as sunshine_hours,
    cast({{ json_text('record', 'wind_speed_10m_max') }} as decimal(5, 1)) as max_wind_kmh,
    _loaded_at as loaded_at
from latest
