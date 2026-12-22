-- The time a change is recorded at. Normally the real time. The simulator can set a
-- pretend time while it creates past activity:  SET acme.now = '2025-03-01 14:00+00'
CREATE FUNCTION app_now() RETURNS timestamptz LANGUAGE sql STABLE AS
$$ SELECT coalesce(nullif(current_setting('acme.now', true), '')::timestamptz, now()) $$;

CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN
    NEW.updated_at := app_now();
    RETURN NEW;
END $$;
