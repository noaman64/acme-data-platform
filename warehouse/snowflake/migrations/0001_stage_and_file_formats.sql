-- Where Snowflake finds our files, and how to read them. The loader uses these names.

-- A stage is a pointer to a folder. Terraform made the integration, which holds the access.
CREATE STAGE IF NOT EXISTS raw___ENV__.ops.lake
    URL = 's3://__LAKE_BUCKET__/raw/'
    STORAGE_INTEGRATION = s3_lake___ENV__
    COMMENT = 'The lake''s raw folder';

-- One JSON record on each line.
CREATE FILE FORMAT IF NOT EXISTS raw___ENV__.ops.json_lines
    TYPE = JSON
    COMPRESSION = GZIP;

-- Parquet keeps each column's type. Without USE_LOGICAL_TYPE, times are read as plain numbers.
CREATE FILE FORMAT IF NOT EXISTS raw___ENV__.ops.parquet_files
    TYPE = PARQUET
    USE_LOGICAL_TYPE = TRUE
    BINARY_AS_TEXT = FALSE;
