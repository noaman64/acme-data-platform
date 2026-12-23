# RAW_ holds data as it arrived. ANALYTICS_ holds the tables that dbt builds.
# dbt and the loader make their own schemas. MARTS is the exception: see access.tf.

locals {
  raw       = { for env, name in local.envs : env => "RAW_${name}" }
  analytics = merge({ for env, name in local.envs : env => "ANALYTICS_${name}" }, { ci = "ANALYTICS_CI" })
}

resource "snowflake_database" "raw" {
  for_each                       = local.raw
  name                           = each.value
  comment                        = "Data as it arrived, for ${each.key}."
  drop_public_schema_on_creation = true
  # How long Time Travel can bring back old or dropped tables.
  data_retention_time_in_days = each.key == "prod" ? 7 : 1
  depends_on                  = [snowflake_current_account.this]
}

resource "snowflake_database" "analytics" {
  for_each                       = local.analytics
  name                           = each.value
  comment                        = "Tables built by dbt, for ${each.key}."
  drop_public_schema_on_creation = true
  data_retention_time_in_days    = each.key == "prod" ? 7 : 1
  depends_on                     = [snowflake_current_account.this]
}

# Made here and not by dbt, because the permission to read "every future table in MARTS"
# can only be given once MARTS exists.
resource "snowflake_schema" "marts" {
  for_each = local.envs
  database = snowflake_database.analytics[each.key].name
  name     = "MARTS"
  comment  = "The final tables, which reports use."
}
