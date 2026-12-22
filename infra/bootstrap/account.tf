# Settings for the whole account.

resource "aws_s3_account_public_access_block" "this" {
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# CloudTrail: a log of every change made in the account.
locals {
  trail_name = "acme-dp-trail"
  trail_arn  = "arn:aws:cloudtrail:${var.region}:${local.account_id}:trail/${local.trail_name}"
}

# The scanner can't see that the bucket_security module sets these. S3's own
# encryption is free; a key of our own would cost $1 a month (AWS-0132).
#trivy:ignore:AWS-0086 trivy:ignore:AWS-0087 trivy:ignore:AWS-0090 trivy:ignore:AWS-0091 trivy:ignore:AWS-0093 trivy:ignore:AWS-0132
resource "aws_s3_bucket" "trail" {
  bucket = "acme-dp-cloudtrail-${local.suffix}"
}

data "aws_iam_policy_document" "trail" {
  statement {
    sid       = "CloudTrailChecksBucket"
    actions   = ["s3:GetBucketAcl"]
    resources = [aws_s3_bucket.trail.arn]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
  }
  statement {
    sid       = "CloudTrailWritesLogs"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.trail.arn}/AWSLogs/${local.account_id}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudtrail.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [local.trail_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "s3:x-amz-acl"
      values   = ["bucket-owner-full-control"]
    }
  }
}

module "trail_security" {
  source            = "../modules/bucket_security"
  bucket            = aws_s3_bucket.trail.bucket
  extra_policy_json = [data.aws_iam_policy_document.trail.json]
}

resource "aws_s3_bucket_lifecycle_configuration" "trail" {
  bucket     = aws_s3_bucket.trail.id
  depends_on = [module.trail_security]
  rule {
    id     = "delete-old-logs"
    status = "Enabled"
    filter {}
    expiration {
      days = 90
    }
    noncurrent_version_expiration {
      noncurrent_days = 7
    }
  }
}

# Uses the free S3 encryption. A key of our own would cost $1 a month.
#trivy:ignore:AWS-0015
resource "aws_cloudtrail" "this" {
  name                       = local.trail_name
  s3_bucket_name             = aws_s3_bucket.trail.id
  is_multi_region_trail      = true
  enable_log_file_validation = true
  depends_on                 = [module.trail_security]
}
