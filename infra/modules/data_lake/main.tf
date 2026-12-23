# Two buckets: the lake (raw files) and artifacts (build files, logs, reports).

variable "env" {
  description = "Environment name."
  type        = string
}

variable "suffix" {
  description = "Account and region, added because bucket names must be unique across AWS."
  type        = string
}

variable "raw_days" {
  description = "Delete raw files after this many days. Null keeps them."
  type        = number
  default     = null
}

# The scanner can't see that the bucket_security module sets these. S3's own
# encryption is free; a key of our own would cost $1 a month (AWS-0132).
#trivy:ignore:AWS-0086 trivy:ignore:AWS-0087 trivy:ignore:AWS-0090 trivy:ignore:AWS-0091 trivy:ignore:AWS-0093 trivy:ignore:AWS-0132
resource "aws_s3_bucket" "lake" {
  bucket = "acme-dp-${var.env}-lake-${var.suffix}"
  lifecycle {
    prevent_destroy = true
  }
}

#trivy:ignore:AWS-0086 trivy:ignore:AWS-0087 trivy:ignore:AWS-0090 trivy:ignore:AWS-0091 trivy:ignore:AWS-0093 trivy:ignore:AWS-0132
resource "aws_s3_bucket" "artifacts" {
  bucket = "acme-dp-${var.env}-artifacts-${var.suffix}"
}

module "lake_security" {
  source = "../bucket_security"
  bucket = aws_s3_bucket.lake.bucket
}

module "artifacts_security" {
  source = "../bucket_security"
  bucket = aws_s3_bucket.artifacts.bucket
}

resource "aws_s3_bucket_lifecycle_configuration" "lake" {
  bucket     = aws_s3_bucket.lake.id
  depends_on = [module.lake_security]

  rule {
    id     = "delete-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  rule {
    id     = "delete-old-rejected-records"
    status = "Enabled"
    filter {
      prefix = "quarantine/"
    }
    expiration {
      days = 30
    }
  }

  # Checked rows are kept in raw/. This gives time to look into a problem file.
  rule {
    id     = "delete-old-inbox-files"
    status = "Enabled"
    filter {
      prefix = "inbox/"
    }
    expiration {
      days = 30
    }
  }

  dynamic "rule" {
    for_each = var.raw_days == null ? [] : [var.raw_days]
    content {
      id     = "delete-old-raw-files"
      status = "Enabled"
      filter {
        prefix = "raw/"
      }
      expiration {
        days = rule.value
      }
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket     = aws_s3_bucket.artifacts.id
  depends_on = [module.artifacts_security]
  rule {
    id     = "delete-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  # Query results can hold guests' details, and can be made again.
  rule {
    id     = "delete-old-query-results"
    status = "Enabled"
    filter {
      prefix = "athena/"
    }
    expiration {
      days = 7
    }
  }
}

output "lake_bucket" {
  description = "Name of the lake bucket."
  value       = aws_s3_bucket.lake.bucket
}

output "artifacts_bucket" {
  description = "Name of the artifacts bucket."
  value       = aws_s3_bucket.artifacts.bucket
}
