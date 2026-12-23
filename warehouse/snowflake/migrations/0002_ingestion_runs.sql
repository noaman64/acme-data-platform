-- One row for each time a batch was loaded, or failed to load. The same columns as in
-- MotherDuck. The loader fills them in by name, so a later migration can add more.
CREATE TABLE IF NOT EXISTS raw___ENV__.ops.ingestion_runs (
    source VARCHAR,
    entity VARCHAR,
    batch_id VARCHAR,
    run_id VARCHAR,
    window_start TIMESTAMPTZ,
    window_end TIMESTAMPTZ,
    status VARCHAR,
    rows_extracted BIGINT,
    rows_loaded BIGINT,
    bytes BIGINT,
    code_version VARCHAR,
    extracted_at TIMESTAMPTZ,
    recorded_at TIMESTAMPTZ,
    label VARCHAR,
    rows_rejected BIGINT,
    extract_seconds DOUBLE,
    load_seconds DOUBLE,
    columns ARRAY
);
