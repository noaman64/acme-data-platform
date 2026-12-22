# The one-off foundation. Applied by hand, never by GitHub, so that the
# automation can't change or delete its own permissions.

terraform {
  required_version = ">= 1.11"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      project    = "acme-dp"
      env        = "shared"
      owner      = "data-platform"
      managed_by = "terraform"
    }
  }
}

variable "region" {
  description = "AWS region for everything."
  type        = string
  default     = "eu-west-2"
}

variable "github_subject" {
  description = "How GitHub identifies this repository to AWS. The numbers are permanent IDs, so a new repository with the same name would not match."
  type        = string
  default     = "repo:noaman64@217619015/acme-data-platform@1502617451"
}

data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  envs       = toset(["dev", "uat", "prod"])
  suffix     = "${local.account_id}-${var.region}"
}
