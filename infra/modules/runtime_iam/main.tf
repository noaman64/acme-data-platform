# The role Airflow uses. It can reach only its own environment.

variable "env" {
  description = "Environment name."
  type        = string
}

variable "region" {
  description = "AWS region."
  type        = string
}

variable "account_id" {
  description = "AWS account number."
  type        = string
}

variable "lake_bucket" {
  description = "Name of the lake bucket."
  type        = string
}

variable "artifacts_bucket" {
  description = "Name of the artifacts bucket."
  type        = string
}

variable "alerts_topic_arn" {
  description = "Address of the alerts topic."
  type        = string
}

data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.account_id}:user/acme-dp-local-runner"]
    }
  }
}

resource "aws_iam_role" "airflow" {
  name                 = "acme-dp-${var.env}-airflow"
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  permissions_boundary = "arn:aws:iam::${var.account_id}:policy/acme-dp-${var.env}-boundary"
}

data "aws_iam_policy_document" "airflow" {
  statement {
    sid       = "ListBuckets"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = ["arn:aws:s3:::${var.lake_bucket}", "arn:aws:s3:::${var.artifacts_bucket}"]
  }
  statement {
    sid     = "ReadAndWriteFiles"
    actions = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"]
    resources = [
      "arn:aws:s3:::${var.lake_bucket}/raw/*",
      "arn:aws:s3:::${var.lake_bucket}/quarantine/*",
      "arn:aws:s3:::${var.artifacts_bucket}/*",
    ]
  }
  statement {
    sid       = "ReadSettingsAndSecrets"
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = ["arn:aws:ssm:${var.region}:${var.account_id}:parameter/acme-dp/${var.env}/*"]
  }
  statement {
    sid       = "SendAlerts"
    actions   = ["sns:Publish"]
    resources = [var.alerts_topic_arn]
  }
}

resource "aws_iam_role_policy" "airflow" {
  name   = "airflow"
  role   = aws_iam_role.airflow.name
  policy = data.aws_iam_policy_document.airflow.json
}

output "airflow_role_arn" {
  description = "Address of the Airflow role."
  value       = aws_iam_role.airflow.arn
}
