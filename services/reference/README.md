# Reference data

The made-up hotels and suppliers, in one file: `src/acme_reference/reference.toml`. The simulator, the mock APIs and the weather collector all read it, so they always agree on which hotels exist.

The hotels are invented. Their map positions are city centres, so the weather is real.

`bank_holidays.toml` holds the official UK bank holidays, from GOV.UK, up to 2029.

## How to run

```python
from acme_reference import load_reference

for hotel in load_reference().hotels:
    print(hotel.name, hotel.total_rooms)
```

To add a hotel or supplier, add it to the file, then run `uv run python scripts/make_dbt_seeds.py`, which copies the list for dbt. Never change or reuse an existing `code`, because other systems store it.

## How to test

```bash
uv run pytest services/reference
```
