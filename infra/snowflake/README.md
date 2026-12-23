# Snowflake

Terraform code for everything in Snowflake that belongs to the whole account, for dev, uat and prod together. It also makes the AWS roles that let Snowflake read our files.

It is only used during the 30-day trial, and is applied by hand. GitHub checks the code, but no workflow applies it.

| File | What it makes |
|---|---|
| `limits.tf` | Spending limits, for the account and for each warehouse. Everything that uses credits waits for these |
| `warehouses.tf` | The computers that run queries: small, and switched off after a minute without work |
| `databases.tf` | `RAW_` and `ANALYTICS_` databases, and `ANALYTICS_CI` |
| `access.tf` | Roles, and what each one may do |
| `users.tf` | One login for each environment's Airflow |
| `lake.tf` | The link between Snowflake and S3, on both sides |

What goes inside the databases is made elsewhere: the raw tables in [warehouse/snowflake/](../../warehouse/README.md), and the rest by dbt.

## Who can do what

| Role | Can do | Used by |
|---|---|---|
| `LOADER_<ENV>` | Build in `RAW_<ENV>` | Airflow, to load files |
| `TRANSFORMER_<ENV>` | Read `RAW_<ENV>`, build in `ANALYTICS_<ENV>` | Airflow, to run dbt |
| `TRANSFORMER_CI` | Read `RAW_PROD`, build in `ANALYTICS_CI` | Nobody yet |
| `REPORTER_<ENV>` | Read `MARTS` in `ANALYTICS_<ENV>` | Power BI, and people in prod |

`ACCOUNTADMIN` can do anything, so it is nobody's default. Terraform uses it only where Snowflake allows no other role.

## How to run

The order of the whole trial is in [the trial plan](../../docs/snowflake-trial-plan.md). Do this once at the start:

1. Run `first_login.sql` in Snowflake's website. It makes Terraform's own login.
2. Write the values that you only know after signing up in `terraform.tfvars`. Git ignores this file:

   ```hcl
   organization_name   = "..."
   account_name        = "..."
   account_credits     = 60
   airflow_public_keys = { dev = "...", uat = "...", prod = "..." }
   report_readers      = ["..."]
   ```

3. Put Terraform's private key in the environment variable `SNOWFLAKE_PRIVATE_KEY`, in full, with its first and last lines.

Then sign in with `aws login`, look at the preview, and make the changes:

```bash
cd infra/snowflake
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
terraform init -backend-config="bucket=acme-dp-tfstate-$ACCOUNT-eu-west-2"
terraform plan -out=plan
terraform apply plan
```

To replace Airflow's key without stopping it: add the new public key to `airflow_next_public_keys` and apply. Change the private key that Airflow uses. Then move the new public key to `airflow_public_keys`, empty the other one, and apply again.

## How to test

This makes a plan against a pretend AWS and Snowflake, so it needs no account:

```bash
cd infra/snowflake
terraform init -backend=false
terraform validate
terraform test
```

It can't show that Snowflake accepts every setting. Only the first real `terraform apply` can.
