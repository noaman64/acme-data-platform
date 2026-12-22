# Settings the code reads at run time. No secrets: Terraform's state stores
# values as plain text, so secrets are set with the AWS command line instead.

variable "env" {
  description = "Environment name."
  type        = string
}

variable "settings" {
  description = "Setting names and values."
  type        = map(string)
}

resource "aws_ssm_parameter" "this" {
  for_each = var.settings
  name     = "/acme-dp/${var.env}/config/${each.key}"
  type     = "String"
  value    = each.value
}
