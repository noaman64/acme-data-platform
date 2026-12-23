-- Replaces uat's raw data with a copy of prod's. MotherDuck shares the storage between the
-- two until one of them changes, so this is quick. Anything only uat had is lost.
CREATE OR REPLACE DATABASE raw_uat FROM raw_prod;
