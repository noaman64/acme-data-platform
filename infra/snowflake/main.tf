# Everything in Snowflake that belongs to the whole account, for dev, uat and prod together,
# and the AWS roles that let Snowflake read our files. Applied by hand during the trial,
# never by GitHub. What goes inside the databases is in warehouse/snowflake/ and transform/.

terraform {
  required_version = ">= 1.11"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    snowflake = {
      source  = "snowflakedb/snowflake"
      version = "~> 2.25"
    }
  }
  # The bucket is passed in when running "terraform init", as in infra/bootstrap.
  backend "s3" {
    key          = "snowflake/terraform.tfstate"
    region       = "eu-west-2"
    use_lockfile = true
  }
}

locals {
  region = "eu-west-2"
  # The names in Snowflake end in DEV, UAT and PROD.
  envs = { dev = "DEV", uat = "UAT", prod = "PROD" }
}

provider "aws" {
  region = local.region
  default_tags {
    tags = {
      project    = "acme-dp"
      env        = "shared"
      owner      = "data-platform"
      managed_by = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

# The private key comes from the environment variable SNOWFLAKE_PRIVATE_KEY, so it is never
# in a file here or in Terraform's state. Snowflake shares out its powers between built-in
# roles, so there is one connection for each role we need.

# Databases, roles, users and permissions. first_login.sql makes this role.
provider "snowflake" {
  organization_name = var.organization_name
  account_name      = var.account_name
  user              = "TERRAFORM"
  authenticator     = "SNOWFLAKE_JWT"
  role              = "TERRAFORM"
}

# Only for what Snowflake allows no other role to do: spending limits, giving them to
# warehouses, account settings and the link to AWS.
provider "snowflake" {
  alias             = "account_admin"
  organization_name = var.organization_name
  account_name      = var.account_name
  user              = "TERRAFORM"
  authenticator     = "SNOWFLAKE_JWT"
  role              = "ACCOUNTADMIN"
  # Changing account settings needs a warehouse. A new trial account comes with this one.
  warehouse = var.first_warehouse
}
