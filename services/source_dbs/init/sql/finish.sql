-- Runs in every database after its tables exist, so no table can be forgotten.

-- Keep updated_at right on every change, and make it quick to search by.
CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END $$;

DO $$
DECLARE t record;
BEGIN
    FOR t IN
        SELECT table_schema, table_name FROM information_schema.columns
        WHERE column_name = 'updated_at'
            AND table_schema NOT IN ('pg_catalog', 'information_schema')
    LOOP
        EXECUTE format(
            'CREATE TRIGGER set_updated_at BEFORE UPDATE ON %I.%I
             FOR EACH ROW EXECUTE FUNCTION set_updated_at()', t.table_schema, t.table_name);
        EXECUTE format('CREATE INDEX ON %I.%I (updated_at)', t.table_schema, t.table_name);
    END LOOP;
END $$;

-- By default every login can open every database. Allow only the two that need this one.
REVOKE ALL ON DATABASE :"database" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"database" TO simulator, :"reader";

SELECT format('GRANT USAGE ON SCHEMA %I TO simulator, %I', nspname, :'reader'),
    format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I', nspname, :'reader'),
    format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA %I TO simulator', nspname),
    format('GRANT USAGE ON ALL SEQUENCES IN SCHEMA %I TO simulator', nspname)
FROM pg_namespace
WHERE nspname !~ '^pg_' AND nspname <> 'information_schema'
\gexec

-- How far the simulator has got, so it can carry on after a stop. The pipelines can't
-- see this, because it is not part of the pretend system.
CREATE SCHEMA simulator;
CREATE TABLE simulator.progress (
    writer text PRIMARY KEY,
    written_until timestamptz NOT NULL
);
GRANT USAGE ON SCHEMA simulator TO simulator;
GRANT SELECT, INSERT, UPDATE ON simulator.progress TO simulator;
