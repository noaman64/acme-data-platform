-- Run once by hand on day 1, in Snowflake's website, as the admin user made at sign-up.
-- Turn on MFA (a second check when you sign in) for that user first.
-- It makes the user and role that Terraform signs in with. Terraform makes everything else.
--
-- Put Terraform's public key in place of <public key>, on one line, without its first and
-- last lines. Don't save the change here.

use role accountadmin;

-- SYSADMIN looks after databases. SECURITYADMIN looks after roles, users and permissions.
create role if not exists terraform comment = 'What Terraform needs to build the account.';
grant role sysadmin to role terraform;
grant role securityadmin to role terraform;
grant role terraform to role accountadmin;

create user if not exists terraform
    type = service
    default_role = terraform
    default_secondary_roles = ()
    rsa_public_key = '<public key>';

grant role terraform to user terraform;
-- Only for spending limits, account settings and the link to AWS. Never its default role.
grant role accountadmin to user terraform;

-- The warehouse that came with the account. Terraform needs it once, before ours exist.
alter warehouse compute_wh set warehouse_size = xsmall auto_suspend = 60;
