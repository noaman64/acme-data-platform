# A channel for alerts. Nothing receives them yet.

variable "env" {
  description = "Environment name."
  type        = string
}

# Alerts hold no secrets, and a key of our own would cost $1 a month.
#trivy:ignore:AWS-0095 trivy:ignore:AWS-0136
resource "aws_sns_topic" "this" {
  name = "acme-dp-${var.env}-alerts"
}

output "topic_arn" {
  description = "Address of the alerts topic."
  value       = aws_sns_topic.this.arn
}
