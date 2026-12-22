-- The right answers, which real companies never have: which records in the other
-- systems are the same person. Only used to mark our guest matching.

CREATE TABLE people (
    person_id uuid PRIMARY KEY,
    first_name text NOT NULL,
    last_name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT app_now(),
    updated_at timestamptz NOT NULL DEFAULT app_now()
);

CREATE TABLE person_records (
    source_system text NOT NULL CHECK (source_system IN ('booking', 'pms', 'loyalty')),
    source_id text NOT NULL,           -- the account, guest or member ID in that system
    person_id uuid NOT NULL REFERENCES people ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT app_now(),
    updated_at timestamptz NOT NULL DEFAULT app_now(),
    PRIMARY KEY (source_system, source_id)
);
CREATE INDEX ON person_records (person_id);
