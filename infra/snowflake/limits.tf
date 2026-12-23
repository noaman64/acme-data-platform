# Spending limits. Everything that can use credits depends on these, so they are made first.
# They only cover warehouses. Snowpipe and other work that Snowflake runs on its own computers
# is not limited, so check its cost by hand.

locals {
  limits = merge({ ACCOUNT = var.account_credits }, var.warehouse_credits)
}

resource "snowflake_resource_monitor" "this" {
  provider     = snowflake.account_admin
  for_each     = local.limits
  name         = "${each.key}_LIMIT"
  credit_quota = each.value

  # The usual monthly limit would start again from nothing in the middle of the trial.
  frequency       = "NEVER"
  start_timestamp = "IMMEDIATELY"

  notify_triggers = [50, 75, 90]
  # At 100% no new query can start. At 110% the ones still running are stopped too.
  suspend_trigger           = 100
  suspend_immediate_trigger = 110

  lifecycle {
    # Snowflake turns "IMMEDIATELY" into a date, which must not look like a change.
    ignore_changes = [start_timestamp]
  }
}

resource "snowflake_current_account" "this" {
  provider         = snowflake.account_admin
  resource_monitor = snowflake_resource_monitor.this["ACCOUNT"].fully_qualified_name

  # A time without a zone is taken to be in the session's zone, which is Los Angeles unless
  # we say otherwise. The dbt project relies on this being UTC.
  timezone = "UTC"
}
