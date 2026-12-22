# Where Terraform keeps its record of what it has created.

# The scanner can't see that the bucket_security module sets these. S3's own
# encryption is free; a key of our own would cost $1 a month (AWS-0132).
#trivy:ignore:AWS-0086 trivy:ignore:AWS-0087 trivy:ignore:AWS-0090 trivy:ignore:AWS-0091 trivy:ignore:AWS-0093 trivy:ignore:AWS-0132
resource "aws_s3_bucket" "state" {
  bucket = "acme-dp-tfstate-${local.suffix}"
  lifecycle {
    prevent_destroy = true
  }
}

module "state_security" {
  source = "../modules/bucket_security"
  bucket = aws_s3_bucket.state.bucket
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket     = aws_s3_bucket.state.id
  depends_on = [module.state_security]
  rule {
    id     = "delete-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 90
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}
