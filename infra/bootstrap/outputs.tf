output "state_bucket" {
  description = "Bucket that holds Terraform's state."
  value       = aws_s3_bucket.state.id
}

output "github_role_arns" {
  description = "Roles that GitHub Actions uses."
  value       = { for key, role in aws_iam_role.github : key => role.arn }
}

output "boundary_arns" {
  description = "Permission limit to put on every role in each environment."
  value       = { for env, policy in aws_iam_policy.boundary : env => policy.arn }
}
