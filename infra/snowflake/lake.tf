# Lets Snowflake read each environment's raw files in S3, without a stored key.
#
# Each side needs to know about the other: Snowflake needs the AWS role's address, and the role
# must name Snowflake's AWS user and a code called the external ID. We choose the role's name, so
# its address is known before it exists. That lets Terraform make the Snowflake side first, read
# the other two values from it, and then make the role, all in one go.

locals {
  account_id = data.aws_caller_identity.current.account_id
  lakes      = { for env in keys(local.envs) : env => "acme-dp-${env}-lake-${local.account_id}-${local.region}" }
}

# If this is ever made again, the external ID changes. Applying Terraform updates the role.
resource "snowflake_storage_integration_aws" "lake" {
  provider                  = snowflake.account_admin
  for_each                  = local.lakes
  name                      = "S3_LAKE_${local.envs[each.key]}"
  enabled                   = true
  storage_provider          = "S3"
  storage_allowed_locations = ["s3://${each.value}/raw/"]
  storage_aws_role_arn      = "arn:aws:iam::${local.account_id}:role/acme-dp-${each.key}-snowflake"
}

data "aws_iam_policy_document" "trust" {
  for_each = snowflake_storage_integration_aws.lake
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "AWS"
      identifiers = [each.value.describe_output[0].iam_user_arn]
    }
    # Other Snowflake customers don't know our external ID, so they can't use this role.
    condition {
      test     = "StringEquals"
      variable = "sts:ExternalId"
      values   = [each.value.describe_output[0].external_id]
    }
  }
}

data "aws_iam_policy_document" "read_raw" {
  for_each = local.lakes
  statement {
    sid       = "ReadRawFiles"
    actions   = ["s3:GetObject"]
    resources = ["arn:aws:s3:::${each.value}/raw/*"]
  }
  statement {
    sid       = "FindBucket"
    actions   = ["s3:GetBucketLocation"]
    resources = ["arn:aws:s3:::${each.value}"]
  }
  statement {
    sid       = "ListRawFiles"
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${each.value}"]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["raw/*"]
    }
  }
}

resource "aws_iam_role" "snowflake" {
  for_each             = local.lakes
  name                 = "acme-dp-${each.key}-snowflake"
  assume_role_policy   = data.aws_iam_policy_document.trust[each.key].json
  permissions_boundary = "arn:aws:iam::${local.account_id}:policy/acme-dp-${each.key}-boundary"
  tags                 = { env = each.key }
}

resource "aws_iam_role_policy" "snowflake" {
  for_each = local.lakes
  name     = "read-raw-files"
  role     = aws_iam_role.snowflake[each.key].name
  policy   = data.aws_iam_policy_document.read_raw[each.key].json
}
