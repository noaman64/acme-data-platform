# Who can do what, in two layers:
#   database roles say what can be done to one database: R to read it, RW to build in it;
#   account roles match a job (LOADER, TRANSFORMER, REPORTER) and are given database roles.
# People and programs only ever get account roles. A role from one environment is never given
# anything from another, except that CI reads prod's raw data, as it does in MotherDuck.

locals {
  databases = merge(
    { for env, database in snowflake_database.raw : database.name => database.name },
    { for env, database in snowflake_database.analytics : database.name => database.name },
  )
  # CI's tables are temporary and nobody reports from them, so they have no R.
  readable = { for name, database in local.databases : name => database if name != "ANALYTICS_CI" }

  # Each account role, the database roles it has, and the warehouse it uses.
  account_roles = merge(
    { for env, name in local.envs : "LOADER_${name}" => {
      databases = ["RAW_${name}.RW"]
      warehouse = "LOADING_WH_${name}"
    } },
    { for env, name in local.envs : "TRANSFORMER_${name}" => {
      databases = ["RAW_${name}.R", "ANALYTICS_${name}.RW"]
      warehouse = "TRANSFORMING_WH_${name}"
    } },
    { for env, name in local.envs : "REPORTER_${name}" => {
      databases = ["ANALYTICS_${name}.R"]
      warehouse = "REPORTING_WH"
    } },
    { TRANSFORMER_CI = {
      databases = ["RAW_PROD.R", "ANALYTICS_CI.RW"]
      warehouse = "TRANSFORMING_WH_DEV"
    } },
  )
  role_databases = merge([
    for role, access in local.account_roles : {
      for database_role in access.databases : "${role} ${database_role}" => {
        role          = role
        database_role = database_role
      }
    }
  ]...)

  # Both kinds of database role, by their short name such as RAW_DEV.R.
  database_roles = merge(
    { for name, role in snowflake_database_role.read : "${name}.R" => role.fully_qualified_name },
    { for name, role in snowflake_database_role.build : "${name}.RW" => role.fully_qualified_name },
  )
}

# --- Database roles ---

resource "snowflake_database_role" "read" {
  for_each = local.readable
  database = each.value
  name     = "R"
  comment  = startswith(each.key, "RAW_") ? "Read every table." : "Read the final tables."
}

# Whoever creates a table owns it, so a role that builds needs no permission on each table.
resource "snowflake_database_role" "build" {
  for_each = local.databases
  database = each.value
  name     = "RW"
  comment  = "Make schemas, and own what is in them."
}

resource "snowflake_grant_privileges_to_database_role" "read_database" {
  for_each           = snowflake_database_role.read
  database_role_name = each.value.fully_qualified_name
  privileges         = ["USAGE"]
  on_database        = each.value.database
}

resource "snowflake_grant_privileges_to_database_role" "build_database" {
  for_each           = snowflake_database_role.build
  database_role_name = each.value.fully_qualified_name
  privileges         = ["USAGE", "CREATE SCHEMA"]
  on_database        = each.value.database
}

# "Future" permissions are given to each new schema or table as it is made. The raw tables
# don't exist yet, so nothing else is needed.
resource "snowflake_grant_privileges_to_database_role" "read_raw_schemas" {
  for_each           = snowflake_database.raw
  database_role_name = snowflake_database_role.read[each.value.name].fully_qualified_name
  privileges         = ["USAGE"]
  on_schema {
    future_schemas_in_database = each.value.name
  }
}

resource "snowflake_grant_privileges_to_database_role" "read_raw_tables" {
  for_each           = snowflake_database.raw
  database_role_name = snowflake_database_role.read[each.value.name].fully_qualified_name
  privileges         = ["SELECT"]
  on_schema_object {
    future {
      object_type_plural = "TABLES"
      in_database        = each.value.name
    }
  }
}

# Reports may only see MARTS. The steps before it hold personal details that aren't hidden.
resource "snowflake_grant_privileges_to_database_role" "read_marts_schema" {
  for_each           = snowflake_schema.marts
  database_role_name = snowflake_database_role.read[each.value.database].fully_qualified_name
  privileges         = ["USAGE"]
  on_schema {
    schema_name = each.value.fully_qualified_name
  }
}

resource "snowflake_grant_privileges_to_database_role" "read_marts" {
  for_each = {
    for pair in setproduct(keys(local.envs), ["TABLES", "VIEWS", "DYNAMIC TABLES"]) :
    "${pair[0]} ${lower(pair[1])}" => { env = pair[0], kind = pair[1] }
  }
  database_role_name = snowflake_database_role.read[snowflake_schema.marts[each.value.env].database].fully_qualified_name
  privileges         = ["SELECT"]
  on_schema_object {
    future {
      object_type_plural = each.value.kind
      in_schema          = snowflake_schema.marts[each.value.env].fully_qualified_name
    }
  }
}

resource "snowflake_grant_privileges_to_database_role" "build_marts" {
  for_each           = snowflake_schema.marts
  database_role_name = snowflake_database_role.build[each.value.database].fully_qualified_name
  privileges         = ["USAGE", "CREATE TABLE", "CREATE VIEW", "CREATE DYNAMIC TABLE"]
  on_schema {
    schema_name = each.value.fully_qualified_name
  }
}

# --- Account roles ---

resource "snowflake_account_role" "this" {
  for_each = local.account_roles
  name     = each.key
}

resource "snowflake_grant_database_role" "this" {
  for_each           = local.role_databases
  database_role_name = local.database_roles[each.value.database_role]
  parent_role_name   = snowflake_account_role.this[each.value.role].name
}

resource "snowflake_grant_privileges_to_account_role" "warehouse" {
  for_each          = local.account_roles
  account_role_name = snowflake_account_role.this[each.key].name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.this[each.value.warehouse].name
  }
}

# Lets the loader's migrations make a stage, which is Snowflake's pointer to our files.
resource "snowflake_grant_privileges_to_account_role" "lake" {
  for_each          = local.envs
  account_role_name = snowflake_account_role.this["LOADER_${each.value}"].name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "INTEGRATION"
    object_name = snowflake_storage_integration_aws.lake[each.key].name
  }
}

# SYSADMIN is the built-in role that looks after objects, so it can do whatever these can.
resource "snowflake_grant_account_role" "to_sysadmin" {
  for_each         = snowflake_account_role.this
  role_name        = each.value.name
  parent_role_name = "SYSADMIN"
}

resource "snowflake_grant_account_role" "report_readers" {
  for_each  = var.report_readers
  role_name = snowflake_account_role.this["REPORTER_PROD"].name
  user_name = each.value
}
