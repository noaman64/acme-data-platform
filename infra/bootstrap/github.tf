# Lets GitHub Actions log in to AWS without a stored key.
#   plan role:   pull requests can preview changes, but not make them.
#   deploy role: only the GitHub Environment of the same name can use it.

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

locals {
  # Every role, and who is allowed to use it.
  github_roles = merge(
    { for env in local.envs : "${env}-plan" => { env = env, subject = "${var.github_subject}:pull_request" } },
    { for env in local.envs : "${env}-deploy" => { env = env, subject = "${var.github_subject}:environment:${env}" } },
  )
}

data "aws_iam_policy_document" "github_trust" {
  for_each = local.github_roles
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [each.value.subject]
    }
  }
}

resource "aws_iam_role" "github" {
  for_each             = local.github_roles
  name                 = "acme-dp-${each.value.env}-gha-${endswith(each.key, "-plan") ? "plan" : "deploy"}"
  assume_role_policy   = data.aws_iam_policy_document.github_trust[each.key].json
  max_session_duration = 3600
}

# Plan: read settings, never the data files or the secrets.
data "aws_iam_policy_document" "plan" {
  for_each = local.envs
  statement {
    sid       = "ReadState"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.state.arn}/envs/${each.key}/*"]
  }
  statement {
    sid       = "ListState"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["envs/${each.key}/*"]
    }
  }
  statement {
    sid = "ReadBucketSettings"
    actions = [
      "s3:GetAccelerateConfiguration",
      "s3:GetBucket*",
      "s3:GetEncryptionConfiguration",
      "s3:GetLifecycleConfiguration",
      "s3:GetReplicationConfiguration",
      "s3:ListBucket",
      "s3:ListTagsForResource",
    ]
    resources = ["arn:aws:s3:::acme-dp-${each.key}-*"]
  }
  statement {
    sid     = "ReadRoles"
    actions = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListRoleTags"]
    resources = [
      "arn:aws:iam::${local.account_id}:role/acme-dp-${each.key}-*",
    ]
  }
  statement {
    sid       = "ReadSettings"
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:ListTagsForResource"]
    resources = ["arn:aws:ssm:${var.region}:${local.account_id}:parameter/acme-dp/${each.key}/config/*"]
  }
  statement {
    sid       = "ListParameterNames"
    actions   = ["ssm:DescribeParameters"]
    resources = ["*"]
  }
  statement {
    sid       = "ReadAlertTopics"
    actions   = ["sns:GetTopicAttributes", "sns:GetSubscriptionAttributes", "sns:ListTagsForResource", "sns:ListSubscriptionsByTopic"]
    resources = ["arn:aws:sns:${var.region}:${local.account_id}:acme-dp-${each.key}-*"]
  }
  statement {
    sid       = "ReadFunctions"
    actions   = ["lambda:Get*", "lambda:List*"]
    resources = ["arn:aws:lambda:${var.region}:${local.account_id}:function:acme-dp-${each.key}-*"]
  }
  statement {
    sid       = "ReadLogSettings"
    actions   = ["logs:ListTagsForResource"]
    resources = ["arn:aws:logs:${var.region}:${local.account_id}:log-group:/aws/lambda/acme-dp-${each.key}-*"]
  }
  statement {
    sid     = "ReadCatalogue"
    actions = ["glue:GetDatabase", "glue:GetTable", "glue:GetTags", "glue:GetPartitionIndexes"]
    resources = [
      "arn:aws:glue:${var.region}:${local.account_id}:catalog",
      "arn:aws:glue:${var.region}:${local.account_id}:database/acme_dp_${each.key}_*",
      "arn:aws:glue:${var.region}:${local.account_id}:table/acme_dp_${each.key}_*/*",
    ]
  }
  statement {
    sid       = "ReadQuerySettings"
    actions   = ["athena:GetWorkGroup", "athena:ListTagsForResource"]
    resources = ["arn:aws:athena:${var.region}:${local.account_id}:workgroup/acme-dp-${each.key}-*"]
  }
  statement {
    sid       = "ListLogGroupNames"
    actions   = ["logs:DescribeLogGroups"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "plan" {
  for_each = local.envs
  name     = "plan"
  role     = aws_iam_role.github["${each.key}-plan"].name
  policy   = data.aws_iam_policy_document.plan[each.key].json
}

# The most that any role made by a deploy role can ever do. Without this limit,
# a deploy role could create a more powerful role and use that instead.
data "aws_iam_policy_document" "boundary" {
  for_each = local.envs
  statement {
    sid       = "OwnBuckets"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket", "s3:GetBucketLocation", "s3:AbortMultipartUpload"]
    resources = ["arn:aws:s3:::acme-dp-${each.key}-*"]
  }
  statement {
    sid       = "OwnSettings"
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = ["arn:aws:ssm:${var.region}:${local.account_id}:parameter/acme-dp/${each.key}/*"]
  }
  statement {
    sid       = "OwnAlerts"
    actions   = ["sns:Publish"]
    resources = ["arn:aws:sns:${var.region}:${local.account_id}:acme-dp-${each.key}-*"]
  }
  statement {
    sid       = "OwnFunctionLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${var.region}:${local.account_id}:log-group:/aws/lambda/acme-dp-${each.key}-*"]
  }
}

resource "aws_iam_policy" "boundary" {
  for_each    = local.envs
  name        = "acme-dp-${each.key}-boundary"
  description = "The most any ${each.key} role can do."
  policy      = data.aws_iam_policy_document.boundary[each.key].json
}

# Deploy: manage this environment's resources and nothing else.
data "aws_iam_policy_document" "deploy" {
  for_each = local.envs
  source_policy_documents = [
    data.aws_iam_policy_document.plan[each.key].json,
  ]
  statement {
    sid       = "WriteState"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.state.arn}/envs/${each.key}/*"]
  }
  statement {
    sid       = "ReleaseStateLock"
    actions   = ["s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/envs/${each.key}/*.tflock"]
  }
  statement {
    sid = "ManageBuckets"
    actions = [
      "s3:CreateBucket",
      "s3:DeleteBucket",
      "s3:DeleteBucketPolicy",
      "s3:PutBucket*",
      "s3:PutEncryptionConfiguration",
      "s3:PutLifecycleConfiguration",
      "s3:TagResource",
      "s3:UntagResource",
    ]
    resources = ["arn:aws:s3:::acme-dp-${each.key}-*"]
  }
  statement {
    sid       = "ManageSettings"
    actions   = ["ssm:PutParameter", "ssm:DeleteParameter", "ssm:AddTagsToResource", "ssm:RemoveTagsFromResource"]
    resources = ["arn:aws:ssm:${var.region}:${local.account_id}:parameter/acme-dp/${each.key}/config/*"]
  }
  statement {
    sid       = "ManageAlertTopics"
    actions   = ["sns:CreateTopic", "sns:DeleteTopic", "sns:SetTopicAttributes", "sns:Subscribe", "sns:Unsubscribe", "sns:SetSubscriptionAttributes", "sns:TagResource", "sns:UntagResource"]
    resources = ["arn:aws:sns:${var.region}:${local.account_id}:acme-dp-${each.key}-*"]
  }
  statement {
    sid = "ManageFunctions"
    actions = [
      "lambda:AddPermission",
      "lambda:CreateFunction",
      "lambda:DeleteFunction",
      "lambda:DeleteFunctionEventInvokeConfig",
      "lambda:PutFunctionEventInvokeConfig",
      "lambda:RemovePermission",
      "lambda:TagResource",
      "lambda:UntagResource",
      "lambda:UpdateFunctionCode",
      "lambda:UpdateFunctionConfiguration",
      "lambda:UpdateFunctionEventInvokeConfig",
    ]
    resources = ["arn:aws:lambda:${var.region}:${local.account_id}:function:acme-dp-${each.key}-*"]
  }
  statement {
    sid       = "ManageFunctionLogs"
    actions   = ["logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy", "logs:TagResource", "logs:UntagResource"]
    resources = ["arn:aws:logs:${var.region}:${local.account_id}:log-group:/aws/lambda/acme-dp-${each.key}-*"]
  }
  statement {
    sid     = "ManageCatalogue"
    actions = ["glue:CreateDatabase", "glue:UpdateDatabase", "glue:DeleteDatabase", "glue:CreateTable", "glue:UpdateTable", "glue:DeleteTable", "glue:TagResource", "glue:UntagResource"]
    resources = [
      "arn:aws:glue:${var.region}:${local.account_id}:catalog",
      "arn:aws:glue:${var.region}:${local.account_id}:database/acme_dp_${each.key}_*",
      "arn:aws:glue:${var.region}:${local.account_id}:table/acme_dp_${each.key}_*/*",
    ]
  }
  statement {
    sid       = "ManageQuerySettings"
    actions   = ["athena:CreateWorkGroup", "athena:UpdateWorkGroup", "athena:DeleteWorkGroup", "athena:TagResource", "athena:UntagResource"]
    resources = ["arn:aws:athena:${var.region}:${local.account_id}:workgroup/acme-dp-${each.key}-*"]
  }
  # A function may only be given one of this environment's own roles.
  statement {
    sid       = "GiveRolesToFunctions"
    actions   = ["iam:PassRole"]
    resources = ["arn:aws:iam::${local.account_id}:role/acme-dp-${each.key}-*"]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["lambda.amazonaws.com"]
    }
  }
  # Changing what a role can do is allowed only if the role has the limit above.
  statement {
    sid       = "ManageLimitedRoles"
    actions   = ["iam:CreateRole", "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:PutRolePermissionsBoundary"]
    resources = ["arn:aws:iam::${local.account_id}:role/acme-dp-${each.key}-*"]
    condition {
      test     = "StringEquals"
      variable = "iam:PermissionsBoundary"
      values   = [aws_iam_policy.boundary[each.key].arn]
    }
  }
  statement {
    sid       = "MaintainRoles"
    actions   = ["iam:DeleteRole", "iam:UpdateRole", "iam:UpdateAssumeRolePolicy", "iam:TagRole", "iam:UntagRole", "iam:ListInstanceProfilesForRole"]
    resources = ["arn:aws:iam::${local.account_id}:role/acme-dp-${each.key}-*"]
  }
  statement {
    sid    = "NeverTouchGitHubRoles"
    effect = "Deny"
    not_actions = [
      "iam:Get*",
      "iam:List*",
    ]
    resources = ["arn:aws:iam::${local.account_id}:role/acme-dp-*-gha-*"]
  }
}

resource "aws_iam_role_policy" "deploy" {
  for_each = local.envs
  name     = "deploy"
  role     = aws_iam_role.github["${each.key}-deploy"].name
  policy   = data.aws_iam_policy_document.deploy[each.key].json
}
