"""How the pretend world behaves. These are estimates, chosen to look like a UK hotel group."""

from datetime import date

# The same seed always gives the same world. Changing anything here changes its history.
SEED = 20241223

# The first night anyone stays. It matches the start of the exchange rates.
OPENING = date(2024, 12, 23)
# Nobody books further ahead than this.
MAX_LEAD_DAYS = 300

# The share of rooms we aim to fill, by month, and how each night of the week compares.
OCCUPANCY = (0.55, 0.62, 0.66, 0.72, 0.76, 0.80, 0.86, 0.88, 0.78, 0.72, 0.62, 0.70)
WEEKDAY = (0.86, 0.90, 0.93, 0.97, 1.13, 1.22, 0.80)  # Monday first
BANK_HOLIDAY = 1.15
NIGHTS = {1: 0.36, 2: 0.34, 3: 0.17, 4: 0.07, 5: 0.04, 7: 0.02}

# Prices per room per night, before the season, the day and the hotel change them.
ROOM_PRICE = {"standard": 98, "superior": 132, "suite": 215}
HOTEL_PRICE = {"EDI": 1.18, "YRK": 1.02, "WIN": 1.10, "BTH": 1.12, "BTN": 1.00, "CDF": 0.88}
# Meals included in the price, per adult per night.
PACKAGE_PRICE = {"RO": 0, "BB": 14, "DBB": 46}
PACKAGE_SHARE = {"RO": 0.30, "BB": 0.50, "DBB": 0.20}
PRICE_RISE_PER_YEAR = 0.04

# What guests do.
RETURNING_GUEST = 0.32
WALK_IN = 0.05
TWO_ROOMS = 0.06
GROUP_PER_HOTEL_DAY = 0.012
CHANGES_BOOKING = 0.12
CANCELS = 0.09  # and more for bookings made far ahead
CANCELS_IF_FAR_AHEAD = 0.20
NO_SHOW = 0.015
PAYMENT_FAILS = 0.03
MOVES_ROOM = 0.02
HAS_MOVED_HOUSE = 0.05
LOYALTY_MEMBER = 0.30
EATS_DINNER = 0.38
DRINKS_AT_BAR = 0.24

# Things that go wrong, which the pipelines must cope with.
OPENS_SECOND_ACCOUNT = 0.05
SECOND_PROFILE = 0.06  # the front desk makes a new guest instead of finding the old one
PROFILES_MERGED = 0.10
ASKS_TO_BE_DELETED = 0.002
MISSING_EMAIL = 0.04
BROKEN_EMAIL = 0.015
MISTYPED_NAME = 0.02
UNKNOWN_CODE = 0.002
NEGATIVE_QUANTITY = 0.002

# The tills. These don't change anything in the other systems.
TILL_BILLS = {"restaurant": 32, "bar": 38}  # a day, besides those charged to rooms
TILL_FILE_LATE = 0.01
TILL_FILE_SENT_TWICE = 0.02
# From this trading day the tills have new software, which nobody told us about. It adds a
# column for tips, and sometimes loses the number of covers.
NEW_TILLS_FROM = date(2026, 12, 22)
TIPS = 0.45
LOSES_COVERS = 0.002

# The outside companies. These don't change anything in the hotels' own systems either.
ORDER_CANCELLED = 0.02
DELIVERED_SHORT = 0.05
OVERCHARGED = 0.03
LEAVES_JOB_PER_DAY = 0.0009  # about a third of the staff each year
MISSES_SHIFT = 0.02
FORGETS_TO_CLOCK_OUT = 0.01
CHANGES_CONSENT = 0.02
