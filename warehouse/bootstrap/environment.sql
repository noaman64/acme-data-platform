-- Creates the databases for one environment. Safe to run more than once.
-- scripts/setup_warehouse.sh replaces __ENV__ with dev, uat or prod.

-- Data as it arrived, plus a schema for records of each load.
CREATE DATABASE IF NOT EXISTS raw___ENV__;
CREATE SCHEMA IF NOT EXISTS raw___ENV__.ops;
CREATE SCHEMA IF NOT EXISTS raw___ENV__.frankfurter;

-- Tables built by dbt, which creates its own schemas.
CREATE DATABASE IF NOT EXISTS analytics___ENV__;
