# One user for each environment's Airflow. A SERVICE user can't have a password: it signs in
# with a private key, which is kept in AWS and never seen by Terraform.

resource "snowflake_service_user" "airflow" {
  for_each = local.envs
  name     = "SVC_AIRFLOW_${each.value}"
  comment  = "Airflow in ${each.key}."

  rsa_public_key   = lookup(var.airflow_public_keys, each.key, null)
  rsa_public_key_2 = lookup(var.airflow_next_public_keys, each.key, null)

  default_role      = snowflake_account_role.this["LOADER_${each.value}"].name
  default_warehouse = snowflake_warehouse.this["LOADING_WH_${each.value}"].name
  # Otherwise every session could use all of the user's roles at once.
  default_secondary_roles_option = "NONE"
  timezone                       = "UTC"
}

# Airflow loads the raw tables as LOADER, and runs dbt as TRANSFORMER.
resource "snowflake_grant_account_role" "airflow" {
  for_each = {
    for pair in setproduct(["LOADER", "TRANSFORMER"], keys(local.envs)) :
    "${pair[0]} ${pair[1]}" => { role = "${pair[0]}_${local.envs[pair[1]]}", env = pair[1] }
  }
  role_name = snowflake_account_role.this[each.value.role].name
  user_name = snowflake_service_user.airflow[each.value.env].name
}
