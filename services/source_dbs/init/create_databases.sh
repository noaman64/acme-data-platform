#!/bin/bash
# Creates the logins and the four databases. Postgres runs this once, on first start.
set -euo pipefail
sql=/docker-entrypoint-initdb.d/sql

# Usage: login <name> <password> [extra permission]
login() {
  psql -v ON_ERROR_STOP=1 -v name="$1" -v password="$2" -U postgres <<SQL
CREATE ROLE :"name" LOGIN ${3:-} PASSWORD :'password';
SQL
}

login simulator "$SIMULATOR_PASSWORD"
login booking_reader "$BOOKING_READER_PASSWORD"
login booking_cdc "$BOOKING_CDC_PASSWORD" REPLICATION
login pms_reader "$PMS_READER_PASSWORD"
login vendors_reader "$VENDORS_READER_PASSWORD"
login truth_reader "$TRUTH_READER_PASSWORD"

for database in booking pms vendors truth; do
  psql -v ON_ERROR_STOP=1 -U postgres -c "CREATE DATABASE $database"
  # One transaction, so a database is either finished or empty.
  psql -v ON_ERROR_STOP=1 -v database="$database" -v reader="${database}_reader" \
    -U postgres -d "$database" --single-transaction \
    -f "$sql/clock.sql" -f "$sql/$database.sql" -f "$sql/finish.sql"
done
psql -v ON_ERROR_STOP=1 -U postgres -d booking --single-transaction -f "$sql/booking_cdc.sql"
