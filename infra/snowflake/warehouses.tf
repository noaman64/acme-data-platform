# A warehouse is the computing power that runs queries. Each kind of work has its own, so
# that they don't slow each other down and we can see what each one costs.

resource "snowflake_warehouse" "this" {
  # Only ACCOUNTADMIN may give a warehouse a spending limit.
  provider = snowflake.account_admin
  for_each = var.warehouse_credits
  name     = each.key

  warehouse_size      = "XSMALL"
  auto_suspend        = 60 # seconds
  auto_resume         = "true"
  initially_suspended = true
  resource_monitor    = snowflake_resource_monitor.this[each.key].fully_qualified_name

  # Stops a query that goes wrong. The normal limit is two days.
  statement_timeout_in_seconds = 1800

  depends_on = [snowflake_current_account.this]
}
