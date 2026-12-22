# The dev environment. The three environments differ only in "locals" and the
# state key below.

terraform {
  required_version = ">= 1.11"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  backend "s3" {
    key          = "envs/dev/terraform.tfstate"
    region       = "eu-west-2"
    use_lockfile = true
  }
}

locals {
  env      = "dev"
  raw_days = 30 # dev data can be collected again
  region   = "eu-west-2"
  account  = data.aws_caller_identity.current.account_id
}

variable "alert_email" {
  description = "Address that receives alerts. Passed in, never written here."
  type        = string
  sensitive   = true
}

provider "aws" {
  region = local.region
  default_tags {
    tags = {
      project    = "acme-dp"
      env        = local.env
      owner      = "data-platform"
      managed_by = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

module "data_lake" {
  source   = "../../modules/data_lake"
  env      = local.env
  suffix   = "${local.account}-${local.region}"
  raw_days = local.raw_days
}

module "alerts" {
  source = "../../modules/alerts"
  env    = local.env
  email  = var.alert_email
}

module "runtime_iam" {
  source           = "../../modules/runtime_iam"
  env              = local.env
  region           = local.region
  account_id       = local.account
  lake_bucket      = module.data_lake.lake_bucket
  artifacts_bucket = module.data_lake.artifacts_bucket
  alerts_topic_arn = module.alerts.topic_arn
}

module "config" {
  source = "../../modules/config"
  env    = local.env
  settings = {
    region             = local.region
    lake_bucket        = module.data_lake.lake_bucket
    artifacts_bucket   = module.data_lake.artifacts_bucket
    raw_database       = "raw_${local.env}"
    analytics_database = "analytics_${local.env}"
  }
}
