-- The result of every load. The same columns as in MotherDuck.
CREATE TABLE IF NOT EXISTS raw___ENV__.ops.ingestion_runs (
    source VARCHAR NOT NULL,
    entity VARCHAR NOT NULL,
    batch_id VARCHAR NOT NULL,
    run_id VARCHAR NOT NULL,
    window_start TIMESTAMPTZ NOT NULL,
    window_end TIMESTAMPTZ NOT NULL,
    status VARCHAR NOT NULL,
    rows_extracted BIGINT NOT NULL,
    rows_loaded BIGINT NOT NULL,
    bytes BIGINT NOT NULL,
    code_version VARCHAR NOT NULL,
    extracted_at TIMESTAMPTZ NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL
);
