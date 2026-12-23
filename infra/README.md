# Infrastructure

Terraform code that creates the AWS resources for the dev, uat and prod environments.

- `bootstrap/`: the one-off foundation, applied by hand.
- `envs/`: the dev, uat and prod environments. They are built the same way and differ only in settings.
- `modules/`: building blocks that the other folders share.
- `snowflake/`: the account for the Snowflake trial, applied by hand. It has [its own instructions](snowflake/README.md).

The environments include a Lambda function. Pack its code before running Terraform on them: `python3 scripts/build_lambda.py`. GitHub makes the changes in each environment as part of [a release](../docs/runbooks/release.md). To preview them yourself, run `make tf-plan ENV=dev`.

## How to run

Sign in with `aws login`, then preview the foundation. This changes nothing:

```bash
cd infra/bootstrap
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
export TF_VAR_github_subject=$(gh api "repos/$(../../scripts/repository.sh)" \
  --jq '"repo:\(.owner.login)@\(.owner.id)/\(.name)@\(.id)"')
terraform init -backend-config="bucket=acme-dp-tfstate-$ACCOUNT-eu-west-2"
terraform plan
```

`TF_VAR_github_subject` names the only repository that may release to AWS. A copy of this project gets its own.

Terraform's state (its record of what it has created) is kept in that bucket.

## How to test

```bash
terraform fmt -check -recursive infra
trivy config infra
```
