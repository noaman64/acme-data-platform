# Plans everything against pretend copies of AWS and Snowflake, so it needs no account.
# Run with: terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{}" }
  }
}
mock_provider "snowflake" {}
mock_provider "snowflake" {
  alias = "account_admin"
}

variables {
  organization_name   = "EXAMPLE"
  account_name        = "TRIAL"
  airflow_public_keys = { dev = "MIIB" }
  report_readers      = ["SOMEBODY"]
}

run "plan" {
  command = plan

  assert {
    condition = alltrue([
      for warehouse in snowflake_warehouse.this :
      warehouse.warehouse_size == "XSMALL" && warehouse.auto_suspend == 60 && warehouse.initially_suspended
    ])
    error_message = "Every warehouse must be small, stop when idle and start switched off."
  }
  assert {
    condition     = alltrue([for limit in snowflake_resource_monitor.this : limit.suspend_trigger == 100])
    error_message = "Every spending limit must stop its warehouse at 100%."
  }
  assert {
    condition     = length(snowflake_resource_monitor.this) == length(snowflake_warehouse.this) + 1
    error_message = "Every warehouse, and the account, needs a spending limit."
  }
  assert {
    condition = alltrue([
      for key, grant in local.role_databases :
      endswith(split(".", grant.database_role)[0], split("_", grant.role)[1]) || grant.role == "TRANSFORMER_CI"
    ])
    error_message = "A role must only reach its own environment."
  }
  assert {
    condition     = length(snowflake_grant_account_role.report_readers) == 1
    error_message = "People only get to read prod's reports."
  }
}
