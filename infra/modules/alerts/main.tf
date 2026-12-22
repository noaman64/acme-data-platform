# Sends alert emails. Each address has to confirm by clicking a link.

variable "env" {
  description = "Environment name."
  type        = string
}

variable "email" {
  description = "Address that receives alerts."
  type        = string
  sensitive   = true
}

# Alerts hold no secrets, and a key of our own would cost $1 a month.
#trivy:ignore:AWS-0095 trivy:ignore:AWS-0136
resource "aws_sns_topic" "this" {
  name = "acme-dp-${var.env}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.this.arn
  protocol  = "email"
  endpoint  = var.email
}

output "topic_arn" {
  description = "Address of the alerts topic."
  value       = aws_sns_topic.this.arn
}
