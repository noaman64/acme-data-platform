output "account" {
  description = "The account identifier, for SNOWFLAKE_ACCOUNT."
  value       = "${var.organization_name}-${var.account_name}"
}

output "aws_role_arns" {
  description = "The AWS role that Snowflake uses in each environment."
  value       = { for env, role in aws_iam_role.snowflake : env => role.arn }
}
