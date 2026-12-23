-- One raw table for each kind of JSON record. VARIANT holds a whole record as it arrived, and
-- dbt splits it into columns later. The other columns say where each row came from.
--
-- The front desk's tables are not here. Its files are Parquet, which says what the columns
-- are, so the loader makes those tables from the first file, as it does in MotherDuck.

CREATE SCHEMA IF NOT EXISTS raw___ENV__.pms;

CREATE SCHEMA IF NOT EXISTS raw___ENV__.booking_cdc;
CREATE TABLE IF NOT EXISTS raw___ENV__.booking_cdc.accounts (
    record VARIANT NOT NULL,
    _batch_id VARCHAR NOT NULL,
    _run_id VARCHAR NOT NULL,
    _source_file VARCHAR NOT NULL,
    _window_start TIMESTAMPTZ NOT NULL,
    _window_end TIMESTAMPTZ NOT NULL,
    _extracted_at TIMESTAMPTZ NOT NULL,
    _loaded_at TIMESTAMPTZ NOT NULL
);
-- The rest have the same columns.
CREATE TABLE IF NOT EXISTS raw___ENV__.booking_cdc.bookings LIKE raw___ENV__.booking_cdc.accounts;
CREATE TABLE IF NOT EXISTS raw___ENV__.booking_cdc.booking_lines LIKE raw___ENV__.booking_cdc.accounts;
CREATE TABLE IF NOT EXISTS raw___ENV__.booking_cdc.payments LIKE raw___ENV__.booking_cdc.accounts;

CREATE SCHEMA IF NOT EXISTS raw___ENV__.epos;
CREATE TABLE IF NOT EXISTS raw___ENV__.epos.check_lines LIKE raw___ENV__.booking_cdc.accounts;

CREATE SCHEMA IF NOT EXISTS raw___ENV__.frankfurter;
CREATE TABLE IF NOT EXISTS raw___ENV__.frankfurter.rates LIKE raw___ENV__.booking_cdc.accounts;

CREATE SCHEMA IF NOT EXISTS raw___ENV__.loyalty;
CREATE TABLE IF NOT EXISTS raw___ENV__.loyalty.members LIKE raw___ENV__.booking_cdc.accounts;
CREATE TABLE IF NOT EXISTS raw___ENV__.loyalty.points LIKE raw___ENV__.booking_cdc.accounts;

CREATE SCHEMA IF NOT EXISTS raw___ENV__.open_meteo;
CREATE TABLE IF NOT EXISTS raw___ENV__.open_meteo.daily_weather LIKE raw___ENV__.booking_cdc.accounts;

CREATE SCHEMA IF NOT EXISTS raw___ENV__.procurement;
CREATE TABLE IF NOT EXISTS raw___ENV__.procurement.suppliers LIKE raw___ENV__.booking_cdc.accounts;
CREATE TABLE IF NOT EXISTS raw___ENV__.procurement.purchase_orders LIKE raw___ENV__.booking_cdc.accounts;
CREATE TABLE IF NOT EXISTS raw___ENV__.procurement.invoices LIKE raw___ENV__.booking_cdc.accounts;

CREATE SCHEMA IF NOT EXISTS raw___ENV__.workforce;
CREATE TABLE IF NOT EXISTS raw___ENV__.workforce.employees LIKE raw___ENV__.booking_cdc.accounts;
CREATE TABLE IF NOT EXISTS raw___ENV__.workforce.pay_rates LIKE raw___ENV__.booking_cdc.accounts;
CREATE TABLE IF NOT EXISTS raw___ENV__.workforce.shifts LIKE raw___ENV__.booking_cdc.accounts;
CREATE TABLE IF NOT EXISTS raw___ENV__.workforce.clock_ins LIKE raw___ENV__.booking_cdc.accounts;
