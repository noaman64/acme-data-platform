-- Lets a change data capture tool follow every insert, update and delete.

GRANT CONNECT ON DATABASE booking TO booking_cdc;
GRANT USAGE ON SCHEMA public TO booking_cdc;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO booking_cdc;

-- The list of tables to follow.
CREATE PUBLICATION booking_changes FOR TABLE accounts, bookings, booking_lines, payments;

-- Log the whole old row on updates and deletes, not only its ID. It makes the log
-- bigger, which is fine for tables this small.
ALTER TABLE accounts REPLICA IDENTITY FULL;
ALTER TABLE bookings REPLICA IDENTITY FULL;
ALTER TABLE booking_lines REPLICA IDENTITY FULL;
ALTER TABLE payments REPLICA IDENTITY FULL;
