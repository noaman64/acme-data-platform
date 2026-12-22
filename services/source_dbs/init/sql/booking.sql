-- The online booking platform: a modern system with long random IDs.
-- Contact details are not checked, because real people mistype them.

CREATE TABLE accounts (
    account_id uuid PRIMARY KEY,
    email text,
    phone text,
    first_name text,
    last_name text,
    postcode text,
    created_at timestamptz NOT NULL DEFAULT app_now(),
    updated_at timestamptz NOT NULL DEFAULT app_now()
);

CREATE TABLE bookings (
    booking_id uuid PRIMARY KEY,
    booking_ref text NOT NULL UNIQUE,  -- what the guest is given; the PMS stores it too
    account_id uuid NOT NULL REFERENCES accounts,
    hotel_code text NOT NULL,
    status text NOT NULL,              -- confirmed, cancelled
    channel text NOT NULL,             -- web, app, phone
    package_code text NOT NULL,        -- RO room only, BB breakfast, DBB dinner too
    group_ref text,                    -- shared by bookings made together
    arrival_date date NOT NULL,
    departure_date date NOT NULL,
    adults int NOT NULL,
    children int NOT NULL DEFAULT 0,
    total_amount numeric(10, 2) NOT NULL,
    currency text NOT NULL DEFAULT 'GBP',
    cancelled_at timestamptz,
    cancellation_fee numeric(10, 2),
    created_at timestamptz NOT NULL DEFAULT app_now(),
    updated_at timestamptz NOT NULL DEFAULT app_now()
);
CREATE INDEX ON bookings (account_id);

CREATE TABLE booking_lines (
    booking_line_id uuid PRIMARY KEY,
    booking_id uuid NOT NULL REFERENCES bookings ON DELETE CASCADE,
    room_type text NOT NULL,
    quantity int NOT NULL,
    nights int NOT NULL,
    -- The package price per room per night. It covers the room and any meals.
    nightly_price numeric(10, 2) NOT NULL,
    line_amount numeric(10, 2) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT app_now(),
    updated_at timestamptz NOT NULL DEFAULT app_now()
);
CREATE INDEX ON booking_lines (booking_id);

CREATE TABLE payments (
    payment_id uuid PRIMARY KEY,
    booking_id uuid NOT NULL REFERENCES bookings ON DELETE CASCADE,
    kind text NOT NULL,                -- payment, refund
    method text NOT NULL,              -- card, paypal, voucher
    status text NOT NULL,              -- pending, completed, failed
    amount numeric(10, 2) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT app_now(),
    updated_at timestamptz NOT NULL DEFAULT app_now()
);
CREATE INDEX ON payments (booking_id);
