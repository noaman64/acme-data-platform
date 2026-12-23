{% docs __overview__ %}

# Acme hotels: the tables and what they mean

Start with the final tables, in the **marts** folder on the left:

- **fct_daily_hotel_pnl** has each hotel's sales, costs and occupancy for each day.
- **fct_** tables hold things that happened, such as bookings, nights and restaurant bills.
- **dim_** tables describe things, such as hotels and guests.
- **mart_guest_profiles** has one row for each guest.

Each table's page says what one row is, what every column means and which tests it passes. The blue button in the corner draws where the data comes from and who uses it.

Measures such as RevPAR are defined once, under **Metrics**.

Personal details are marked `contains_pii`, and are only readable in prod.

{% enddocs %}
