# Till files arrive in the lake bucket's inbox/ folder. Each one starts a Lambda function,
# which checks it and saves the good rows to raw/.

variable "env" {
  description = "Environment name."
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

variable "alerts_topic_arn" {
  description = "Address of the alerts topic."
  type        = string
}

variable "repository_url" {
  description = "Address of the repository, for links in alerts."
  type        = string
}

variable "package" {
  description = "Path to the function's code, made by scripts/build_lambda.py."
  type        = string
}

locals {
  name     = "acme-dp-${var.env}-till-inbox"
  boundary = "arn:aws:iam::${var.account_id}:policy/acme-dp-${var.env}-boundary"
  bucket   = "arn:aws:s3:::${var.lake_bucket}"
}

# The function's own role.

data "aws_iam_policy_document" "function_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "function" {
  name                 = local.name
  assume_role_policy   = data.aws_iam_policy_document.function_trust.json
  permissions_boundary = local.boundary
}

data "aws_iam_policy_document" "function" {
  statement {
    sid       = "ReadInbox"
    actions   = ["s3:GetObject"]
    resources = ["${local.bucket}/inbox/epos/*"]
  }
  statement {
    sid       = "SaveCheckedRows"
    actions   = ["s3:PutObject"]
    resources = ["${local.bucket}/raw/epos/*", "${local.bucket}/quarantine/epos/*"]
  }
  statement {
    sid       = "SendAlerts"
    actions   = ["sns:Publish"]
    resources = [var.alerts_topic_arn]
  }
  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.function.arn}:*"]
  }
}

resource "aws_iam_role_policy" "function" {
  name   = "till-inbox"
  role   = aws_iam_role.function.name
  policy = data.aws_iam_policy_document.function.json
}

# Logs are encrypted by AWS. A key of our own would cost $1 a month.
#trivy:ignore:AWS-0017
resource "aws_cloudwatch_log_group" "function" {
  name              = "/aws/lambda/${local.name}"
  retention_in_days = 30
}

# Tracing would show how calls between many services connect, and here there is only one.
#trivy:ignore:AWS-0066
resource "aws_lambda_function" "this" {
  function_name    = local.name
  description      = "Checks till files as they arrive."
  role             = aws_iam_role.function.arn
  runtime          = "python3.12"
  architectures    = ["x86_64"]
  handler          = "acme_ingestion.lambdas.till_inbox.handler"
  filename         = var.package
  source_code_hash = filebase64sha256(var.package)
  memory_size      = 512
  timeout          = 60

  environment {
    variables = {
      ACME_ENV         = var.env
      ALERTS_TOPIC_ARN = var.alerts_topic_arn
      REPOSITORY_URL   = var.repository_url
      # Saved with every batch, so a file can be traced to the code that wrote it.
      CODE_VERSION = "till-inbox-${substr(filesha256(var.package), 0, 12)}"
    }
  }

  # Otherwise AWS makes its own log group, which keeps logs forever.
  depends_on = [aws_cloudwatch_log_group.function, aws_iam_role_policy.function]
}

# If a file fails three times, send an alert. The file is still in the inbox.
resource "aws_lambda_function_event_invoke_config" "this" {
  function_name          = aws_lambda_function.this.function_name
  maximum_retry_attempts = 2
  destination_config {
    on_failure {
      destination = var.alerts_topic_arn
    }
  }
}

# Lets this one bucket start the function, and nothing else.
resource "aws_lambda_permission" "bucket" {
  statement_id   = "lake-bucket"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.this.function_name
  principal      = "s3.amazonaws.com"
  source_arn     = local.bucket
  source_account = var.account_id
}

resource "aws_s3_bucket_notification" "inbox" {
  bucket = var.lake_bucket
  lambda_function {
    lambda_function_arn = aws_lambda_function.this.arn
    events              = ["s3:ObjectCreated:*"]
    # The function writes to raw/ and quarantine/, so it can never start itself.
    filter_prefix = "inbox/epos/"
  }
  depends_on = [aws_lambda_permission.bucket]
}

# The till company's role. It can add files to the inbox, but can't read or list anything.

data "aws_iam_policy_document" "upload_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${var.account_id}:user/acme-dp-local-runner"]
    }
  }
}

resource "aws_iam_role" "upload" {
  name                 = "acme-dp-${var.env}-till-upload"
  assume_role_policy   = data.aws_iam_policy_document.upload_trust.json
  permissions_boundary = local.boundary
}

data "aws_iam_policy_document" "upload" {
  statement {
    sid       = "AddTillFiles"
    actions   = ["s3:PutObject"]
    resources = ["${local.bucket}/inbox/epos/*"]
  }
}

resource "aws_iam_role_policy" "upload" {
  name   = "add-till-files"
  role   = aws_iam_role.upload.name
  policy = data.aws_iam_policy_document.upload.json
}
