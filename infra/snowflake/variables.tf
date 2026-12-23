# The first two are only known after signing up. Put them in terraform.tfvars, which git
# ignores, or in TF_VAR_ environment variables.

variable "organization_name" {
  description = "First part of the account identifier, before the hyphen."
  type        = string
}

variable "account_name" {
  description = "Second part of the account identifier, after the hyphen."
  type        = string
}

variable "first_warehouse" {
  description = "The warehouse that a new trial account comes with."
  type        = string
  default     = "COMPUTE_WH"
}

variable "airflow_public_keys" {
  description = "Airflow's public key for each environment, on one line without the BEGIN and END lines. Without one, the user exists but can't sign in."
  type        = map(string)
  default     = {}

  validation {
    condition     = alltrue([for env in keys(var.airflow_public_keys) : contains(["dev", "uat", "prod"], env)])
    error_message = "The environments are dev, uat and prod."
  }
}

variable "airflow_next_public_keys" {
  description = "A second public key for each environment, only while replacing a key. Both work until the old one is removed."
  type        = map(string)
  default     = {}
}

variable "report_readers" {
  description = "Snowflake user names of people who may read prod's final tables."
  type        = set(string)
  default     = []
}

# An X-Small warehouse uses one credit for each hour it runs.
variable "account_credits" {
  description = "Credits the whole account may use during the trial. Work it out from the price of a credit at sign-up, and leave some of the free balance for storage and Snowpipe."
  type        = number
  default     = 60
}

variable "warehouse_credits" {
  description = "Credits each warehouse may use during the trial."
  type        = map(number)
  default = {
    LOADING_WH_DEV       = 6
    LOADING_WH_UAT       = 4
    LOADING_WH_PROD      = 6
    TRANSFORMING_WH_DEV  = 15
    TRANSFORMING_WH_UAT  = 7
    TRANSFORMING_WH_PROD = 10
    REPORTING_WH         = 6
  }
}
