# Describes the front desk's raw files as tables, so that any tool that knows AWS Glue can read
# them, and a place to query them with Athena. The files stay where they are.
#
# These are raw copies. A row appears once for each time it changed, and again if an hour was
# collected twice. Keep the newest updated_at for each ID.

variable "env" {
  description = "Environment name."
  type        = string
}

variable "lake_bucket" {
  description = "Name of the lake bucket."
  type        = string
}

variable "artifacts_bucket" {
  description = "Name of the artifacts bucket, where query results are saved."
  type        = string
}

variable "most_bytes_per_query" {
  description = "Athena stops a query that reads more than this. It charges by the amount read."
  type        = number
  default     = 104857600 # 100 MB
}

locals {
  # A test compares this file with the real database.
  tables = jsondecode(file("${path.module}/pms_tables.json"))
}

resource "aws_glue_catalog_database" "raw_pms" {
  name        = "acme_dp_${var.env}_raw_pms"
  description = "Raw copies of the front desk's tables."
}

resource "aws_glue_catalog_table" "pms" {
  for_each      = local.tables
  name          = each.key
  database_name = aws_glue_catalog_database.raw_pms.name
  description   = "Raw copies of ${each.key}. Holds repeats: keep the newest updated_at for each ID."
  table_type    = "EXTERNAL_TABLE"

  # Athena works out the days itself, so nothing has to register each new folder.
  parameters = {
    EXTERNAL                    = "TRUE"
    classification              = "parquet"
    "projection.enabled"        = "true"
    "projection.dt.type"        = "date"
    "projection.dt.format"      = "yyyy-MM-dd"
    "projection.dt.range"       = "2024-02-01,NOW"
    "storage.location.template" = "s3://${var.lake_bucket}/raw/pms/${each.key}/dt=$${dt}/"
  }

  partition_keys {
    name    = "dt"
    type    = "string"
    comment = "The day the window starts, in UTC."
  }

  storage_descriptor {
    location      = "s3://${var.lake_bucket}/raw/pms/${each.key}/"
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
    }

    dynamic "columns" {
      for_each = each.value
      content {
        name = columns.value.name
        type = columns.value.type
      }
    }
  }
}

resource "aws_athena_workgroup" "analysts" {
  name        = "acme-dp-${var.env}-analysts"
  description = "Queries on raw files, with a limit on how much each one reads."

  configuration {
    # People can't turn the limit off in their own settings.
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = false
    bytes_scanned_cutoff_per_query     = var.most_bytes_per_query

    result_configuration {
      output_location = "s3://${var.artifacts_bucket}/athena/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}
